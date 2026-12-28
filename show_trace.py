"""Write an agent run as a readable list: for each turn, the model's reasoning and the tools it called.

    python3 show_trace.py pettersen2016

Writes data/agent_runs/<study>_trace.md. Rejected calls show the message the code sent back.
"""

import json
import pathlib
import sys

from paths import DATASET_ROOT, RUNS_DIR

ROOT = DATASET_ROOT
SHORT = 300  # characters of long inputs and outputs to show


def short(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= SHORT else text[:SHORT] + " ..."


def describe(call):
    """One line for the call: the item it saves, or its main input."""
    arguments = call["input"]
    if "id" in arguments:
        main = (
            arguments.get("finding")
            or arguments.get("claim")
            or arguments.get("title")
            or arguments.get("pattern", "")
        )
        return f"{arguments['id']}: {short(main)}"
    return short(arguments)


def main(study):
    run = json.loads((RUNS_DIR / f"{study}.json").read_text())
    reasons = run.get("reasons", {})
    lines = [
        f"# Agent run: {study}",
        "",
        f"Status: {run['status']}. Cost: {run['cost_usd']} USD. Check first: {', '.join(run['check_first']) or 'none'}.",
        "",
    ]
    for turn in sorted({call["turn"] for call in run["trace"]}):
        lines += [f"## Turn {turn}", ""]
        reason = reasons.get(str(turn))
        if reason:
            lines += [f"> {line}" for line in reason.splitlines()] + [""]
        else:  # runs made before reasons were kept have none at all
            lines += [
                (
                    "(The model showed no reasoning for this turn.)"
                    if reasons
                    else "(Reasons were not kept in this run.)"
                ),
                "",
            ]
        for call in (c for c in run["trace"] if c["turn"] == turn):
            lines.append(f"- **{call['tool']}** {describe(call)}")
            if call["rejected"]:
                lines.append(f"  - REJECTED: {short(call['output'])}")
        lines.append("")
    for claim, disputes in run["disputes"].items():
        lines += [
            f"Dispute {claim}: "
            + "; ".join(
                f"agent {d['agent']}, reviewer {d['reviewer']} ({d['reason']})" for d in disputes
            )
        ]
    out = RUNS_DIR / f"{study}_trace.md"
    out.write_text("\n".join(lines) + "\n")
    print(out)


if __name__ == "__main__":
    main(sys.argv[1])
