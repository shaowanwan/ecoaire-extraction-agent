# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic>=1.0"]
# ///
"""Collect the claims of one paper and check them against the body of the paper.

    uv run run_agent.py baso2024

The agent reads the paper, chooses its tools, and corrects items that the code rejects. A reviewer, a separate
model call, then checks the evidence. Its errors go back to the agent once. Where the two disagree about a claim,
the claim is flagged for a person to decide.

The model's reasoning is kept for each turn. The record is saved even if the run stops with an error.
"""
import argparse
import base64
import json
import os
import pathlib

import anthropic

import prompts
import schemas
from paper import Paper
from record import Record

from paths import DATASET_ROOT, RUNS_DIR

ROOT = DATASET_ROOT
MODEL = "claude-opus-5-5"
PRICE = dict(input=4.0, cache_write=5.0, cache_read=0.2, output=20.0)  # USD per million tokens
MAX_TURNS = 40
MAX_REVIEWS = 2  # the second one covers the corrections
# The model's reasoning comes back as a short summary, kept in the trace so a person can see why it called a tool.
THINKING = {"type": "adaptive", "display": "summarized"}


class Model:
    """Calls the API and adds up the cost."""

    def __init__(self, client, model_name=MODEL):
        self.client, self.spent = client, 0.0
        self.model_name = model_name

    def call(self, effort="high", format=None, **request):
        output_config = {"effort": effort, **({"format": format} if format else {})}
        # fallbacks: if a safety classifier declines (papers on parasites can trigger one), another model answers.
        with self.client.beta.messages.stream(
            model=self.model_name,
            max_tokens=32000,
            output_config=output_config,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **request,
        ) as stream:
            response = stream.get_final_message()
        self._add_cost(response.usage)
        if response.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"Stopped early: {response.stop_reason}")
        return response

    def call_json(self, schema, **request):
        response = self.call(format={"type": "json_schema", "schema": schema}, **request)
        return json.loads(next(block.text for block in response.content if block.type == "text"))

    def _add_cost(self, usage):
        self.spent += (
            usage.input_tokens * PRICE["input"]
            + (usage.cache_creation_input_tokens or 0) * PRICE["cache_write"]
            + (usage.cache_read_input_tokens or 0) * PRICE["cache_read"]
            + usage.output_tokens * PRICE["output"]
        ) / 1e6


class Reviewer:
    """Checks the record without seeing the agent's labels or reasons."""

    def __init__(self, model, record):
        self.model, self.record = model, record
        self.seen = {}  # the version of each item that was reviewed last
        self.problems = {}  # evidence id -> what is wrong
        self.disputes = {}  # claim id -> every label on which agent and reviewer differed
        self.rounds = 0

    def review(self):
        """Review new and changed items. Returns the errors found in the evidence."""
        self.rounds += 1
        evidence = self._changed(
            {i: self._with_passages(e) for i, e in self.record.evidence.items()}
        )
        claims = self._changed({i: self._with_evidence(c) for i, c in self.record.claims.items()})
        if not evidence and not claims:
            return {}
        request = json.dumps(dict(evidence=evidence, claims=claims), ensure_ascii=False, indent=1)
        answer = self.model.call_json(
            schemas.REVIEW,
            effort="medium",
            system=prompts.REVIEWER,
            messages=[{"role": "user", "content": request}],
        )
        checks = {x["id"]: x for x in answer["evidence"]}
        labels = {x["id"]: x for x in answer["claims"]}
        for item in claims:
            self._compare(item["id"], labels.get(item["id"], dict(label="not reviewed", reason="")))
        errors = {}
        for item in evidence:
            check = checks.get(
                item["id"], dict(ok=False, problem="The reviewer skipped this item.")
            )
            self.problems.pop(item["id"], None)
            if not check["ok"]:
                errors[item["id"]] = self.problems[item["id"]] = check["problem"]
        return errors

    def flags(self):
        """Ids a person should check first."""
        record = self.record
        return (
            [i for i in record.evidence if i in self.problems or i not in self.seen]
            + [i for i in record.claims if i in self.disputes or i not in self.seen]
            + [i for i, table in record.tables.items() if table["rows_to_check"]]
        )

    def _changed(self, items):
        changed = [item for i, item in items.items() if self.seen.get(i) != item]
        self.seen.update({item["id"]: item for item in changed})
        return changed

    def _with_passages(self, item):
        shown = {**self.record.tables, **self.record.figures}
        keys = ("id", "finding", "quote", "measure", "comparison", "direction", "statistic")
        return dict(
            {k: item[k] for k in keys},
            passages=self.record.paper.text_of(item["passages"]),
            shown_in=[shown[i] for i in item["shown_in"] if i in shown],
        )

    def _with_evidence(self, claim):
        linked = self.record.linked_evidence(claim["id"]).values()
        return dict(
            {k: claim[k] for k in ("id", "kind", "claim", "quote")},
            evidence=[{k: e[k] for k in ("id", "finding", "quote", "statistic")} for e in linked],
        )

    def _compare(self, claim, answer):
        agent = next(x["label"] for x in self.record.conclusion["claim_labels"] if x["id"] == claim)
        if answer["label"] != agent:
            self.disputes.setdefault(claim, []).append(
                dict(agent=agent, reviewer=answer["label"], reason=answer["reason"])
            )


class Agent:
    def __init__(self, model, paper):
        self.model, self.paper = model, paper
        self.record = Record(paper)
        self.reviewer = Reviewer(model, self.record)
        self.trace, self.reasons, self.done = (
            [],
            {},
            False,
        )  # reasons: turn -> the model's summarised reasoning

    def run(self, max_cost):
        """Let the model work until it finishes. Returns how the run ended."""
        messages = [{"role": "user", "content": self._paper_content()}]
        for turn in range(1, MAX_TURNS + 1):
            response = self.model.call(
                system=prompts.AGENT,
                tools=schemas.TOOL_LIST,
                messages=messages,
                thinking=THINKING,
                cache_control={"type": "ephemeral"},
            )
            self.reasons[turn] = "\n".join(
                getattr(block, block.type)
                for block in response.content
                if block.type in ("thinking", "text") and getattr(block, block.type)
            )
            results = [
                self._use_tool(turn, block)
                for block in response.content
                if block.type == "tool_use"
            ]
            if self.done:
                return "finished"
            if self.model.spent >= max_cost:
                return "stopped: cost limit"
            messages += [
                {"role": "assistant", "content": response.content},
                {
                    "role": "user",
                    "content": results or "Continue, and call finish when you are done.",
                },
            ]
        return "stopped: turn limit"

    def _paper_content(self):
        """The PDF, which shows figures and tables, and its text as numbered passages for exact quotes."""
        pdf = base64.standard_b64encode(pathlib.Path(self.paper.pdf).read_bytes()).decode()
        passages = "\n\n".join(f"[{i}]\n{text}" for i, text in self.paper.passages.items())
        return [
            {
                "type": "document",
                "source": {"type": "base64", "media_type": "application/pdf", "data": pdf},
            },
            {
                "type": "text",
                "text": f"The same paper as numbered passages (page.passage):\n\n{passages}\n\n"
                "Save the record with the tools. You can make many tool calls in one turn.",
            },
        ]

    def _use_tool(self, turn, block):
        """Run one tool call. Errors go back to the model as text, so it can correct itself."""
        try:
            if block.name not in schemas.TOOLS:
                raise ValueError(f"No tool {block.name}.")
            schemas.check_format(block.input, schemas.TOOLS[block.name][1])
            output, failed = (
                getattr(self, f"_tool_{block.name}", self._save)(block.name, dict(block.input)),
                False,
            )
        except ValueError as error:
            output, failed = f"Rejected: {error}", True
        shown = output if isinstance(output, str) else "(page image)"
        self.trace.append(
            dict(turn=turn, tool=block.name, input=block.input, rejected=failed, output=shown)
        )
        print(f"{turn:>2} {block.name} {block.input.get('id', '')}{'  REJECTED' if failed else ''}")
        return {
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": output,
            "is_error": failed,
        }

    def _save(self, name, args):
        """set_tests, save_study, save_claim, save_table, save_figure and save_evidence are methods of the record."""
        getattr(self.record, name)(**args)
        return "Saved."

    def _tool_search_paper(self, _, args):
        hits = self.paper.search(args["query"])[:15]
        return (
            "\n\n".join(f"[{i}] {self.paper.passages[i]}" for i in hits)
            or "Nothing found. Try fewer words."
        )

    def _tool_view_page(self, _, args):
        data = base64.standard_b64encode(self.paper.page_image(args["page"])).decode()
        return [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}
        ]

    def _tool_delete_item(self, _, args):
        self.record.delete(args["id"])
        return "Deleted."

    def _tool_finish(self, _, args):
        self.record.finish(**args)
        errors = self.reviewer.review()
        if errors and self.reviewer.rounds < MAX_REVIEWS:
            raise ValueError(
                "The reviewer found errors.\n" + "\n".join(f"{i}: {e}" for i, e in errors.items())
            )
        self.done = True
        return "Finished."


def main():
    parser = argparse.ArgumentParser(
        description="Check the claims of one paper against its own evidence."
    )
    parser.add_argument(
        "study", help="Study ID matching a JSON file in data/studies"
    )
    parser.add_argument(
        "--max-cost", type=float, default=1.5, help="stop after about this many USD"
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("ECOAIRE_MODEL", MODEL),
        help="Model id available to your Anthropic account",
    )
    parser.add_argument("--dataset-root", type=pathlib.Path, default=ROOT,
                        help="Directory containing data/studies and the referenced PDFs")
    args = parser.parse_args()
    root = args.dataset_root.expanduser().resolve()
    if pathlib.Path(args.study).name != args.study:
        parser.error("study must be a file stem, not a path")
    study_path = root / "data" / "studies" / f"{args.study}.json"
    if not study_path.is_file():
        parser.error(f"Missing study record: {study_path}. Set --dataset-root or ECOAIRE_DATASET_ROOT.")

    # Only the file location is read here. The agent never sees the existing record or the expert label.
    study = json.loads(study_path.read_text())
    model = Model(anthropic.Anthropic(max_retries=5), model_name=args.model)
    agent = Agent(model, Paper(root / study["pdf"], study["page_offset"]))
    status = "stopped: error"
    try:
        status = agent.run(args.max_cost)
    except Exception as error:
        status = f"stopped: {type(error).__name__}: {error}"
        raise
    finally:
        save(args.study, status, model, agent)


def save(study, status, model, agent):
    record, reviewer = agent.record, agent.reviewer
    check_first = reviewer.flags()
    result = dict(
        study=study,
        model=model.model_name,
        status=status,
        cost_usd=round(model.spent, 4),
        check_first=check_first,
        disputes=reviewer.disputes,
        problems=reviewer.problems,
        claims=record.claims,
        study_record=record.study,
        tests=record.tests,
        evidence=record.evidence,
        tables=record.tables,
        figures=record.figures,
        conclusion=record.conclusion,
        reasons=agent.reasons,
        trace=agent.trace,
    )
    out = RUNS_DIR / f"{study}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        f"{status}; {len(record.claims)} claims, {len(record.evidence)} evidence items, "
        f"{len(check_first)} to check first; ${model.spent:.2f}; {out}"
    )


if __name__ == "__main__":
    main()
