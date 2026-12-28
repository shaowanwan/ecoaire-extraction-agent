"""Compare an agent run with the row of the Hi Knowledge expert sheet for the same paper, field by field.

    python3 compare_expert.py sheath2015

Reads data/agent_runs/<study>.json and data/derived/ER_1.csv. Writes data/agent_runs/<study>_vs_expert.md. A difference
is not an error by itself: the sheet can be wrong too, so each difference is checked against the paper.
"""

import collections
import csv
import json
import pathlib
import re
import sys

from paths import DATASET_ROOT, RUNS_DIR

ROOT = DATASET_ROOT
FIRST_ROW = 9
COLUMN = dict(
    title=2,
    code=4,
    label=5,
    compared=6,
    indicator=7,
    enemies=8,
    species=25,
    habitat=33,
    design=34,
    setting=35,
    replicates=36,
    replicates_comment=37,
    focal_species=38,
    invasive=39,
)
TAXA = dict(
    zip(
        range(9, 25),
        (
            "plants",
            "algae",
            "fungi",
            "crustaceans",
            "insects",
            "molluscs",
            "other_invertebrates",
            "any_invertebrates",
            "fishes",
            "amphibians",
            "reptiles",
            "birds",
            "mammals",
            "any_vertebrates",
            "any_animals",
            "bacteria_or_viruses",
        ),
    )
)
CONTINENTS = dict(
    zip(
        range(26, 33),
        (
            "north_america",
            "south_america",
            "europe",
            "asia",
            "australia_oceania",
            "africa",
            "antarctica",
        ),
    )
)
DESIGN = {
    "Experimental": "experimental",
    "Experiment": "experimental",
    "Observational or correlational": "observational",
}


def words(text):
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).split()


def expert_rows(title):
    rows = list(csv.reader(open(ROOT / "data/derived/ER_1.csv", encoding="utf-8")))[FIRST_ROW:]
    wanted = words(title)[:8]
    return [
        r for r in rows if len(r) > COLUMN["invasive"] and words(r[COLUMN["title"]])[:8] == wanted
    ]


def label_per_code(tests, labels, main_only):
    """One label per code, as the expert sheet has one row per paper and code. main: only the tests of the hypothesis
    the authors state as their aim. all: every test. Tests with the same code but different labels count as undecided,
    as in Hi Knowledge."""
    found = collections.defaultdict(set)
    for x in labels:
        test = tests[x["id"]]
        if test.get("code") and x["label"] != "not_tested" and (test.get("main") or not main_only):
            found[test["code"]].add(x["label"])
    return {code: next(iter(l)) if len(l) == 1 else "undecided" for code, l in found.items()}


def compare(run, rows):
    study, tests = run["study_record"], run["tests"]
    expert = rows[0]
    expert_labels = {r[COLUMN["code"]].strip(): r[COLUMN["label"]].strip().lower() for r in rows}
    lines = ["| Field | Expert sheet | Agent | Same |", "|---|---|---|---|"]

    def row(field, sheet, agent):
        same = "yes" if sheet == agent else "no"
        show = lambda v: ", ".join(map(str, sorted(v))) if isinstance(v, (set, list)) else str(v)
        lines.append(f"| {field} | {show(sheet)} | {show(agent)} | {same} |")

    for mode, main_only in (("main tests", True), ("all tests", False)):
        agent_labels = label_per_code(tests, run["conclusion"]["test_labels"], main_only)
        row(f"Sub-hypothesis codes, {mode}", set(expert_labels), set(agent_labels))
        for code in sorted(set(expert_labels) | set(agent_labels)):
            row(
                f"Label for {code}, {mode}",
                expert_labels.get(code, "-"),
                agent_labels.get(code, "-"),
            )
    lines += ["", "| Test | Code | Main | Measure | Label |", "|---|---|---|---|---|"]
    labels = {x["id"]: x["label"] for x in run["conclusion"]["test_labels"]}
    lines += [
        f"| {i} | {t.get('code') or '-'} | {'yes' if t.get('main') else 'no'} | {t['measure']} | {labels.get(i, '-')} |"
        for i, t in tests.items()
    ]
    row(
        "Design",
        {DESIGN.get(r[COLUMN["design"]].strip(), r[COLUMN["design"]]) for r in rows},
        {t["design"] for t in tests.values() if t.get("code")},
    )
    row(
        "Setting",
        {r[COLUMN["setting"]].strip().lower() for r in rows},
        {t["setting"] for t in tests.values() if t.get("code")},
    )
    row(
        "Taxa",
        {name for i, name in TAXA.items() if expert[i].strip()}
        - {"any_vertebrates", "any_animals", "any_invertebrates"},
        set(study["taxa"]),
    )
    row("Number of species", int(expert[COLUMN["focal_species"]] or 0), study["focal_species"])
    row(
        "Continents",
        {name for i, name in CONTINENTS.items() if expert[i].strip()},
        set(study["continents"]),
    )
    row("Habitat", expert[COLUMN["habitat"]].strip().lower(), study["habitat"])
    lines += [
        "",
        "Species. Expert: " + expert[COLUMN["species"]].strip(),
        "Species. Agent: " + ", ".join(study["species"]),
        "",
        f"Replicates. Expert: {expert[COLUMN['replicates']]} ({expert[COLUMN['replicates_comment']].strip()})",
        *[
            f"Replicates. Agent, {i} ({t['code']}): {t['replicates']}"
            for i, t in tests.items()
            if t.get("code")
        ],
        "",
        "Definition of invasive. Expert: " + (expert[COLUMN["invasive"]].strip() or "(none)"),
        "Definition of invasive. Agent: " + (study["invasive_definition"] or "(none)"),
    ]
    return "\n".join(lines)


def main():
    name = sys.argv[1]
    run = json.loads((RUNS_DIR / f"{name}.json").read_text())
    if not run.get("study_record"):
        sys.exit(
            "This run was made before the agent recorded the expert sheet fields. Run the agent again."
        )
    citation = json.loads((ROOT / f"data/studies/{name}.json").read_text())["citation"]
    rows = expert_rows(re.split(r"\(\d{4}\)\.? ", citation)[-1])
    if not rows:
        sys.exit("This paper is not in the expert sheet, which covers papers up to 2016.")
    out = RUNS_DIR / f"{name}_vs_expert.md"
    out.write_text(f"# {name}: agent and Hi Knowledge expert sheet\n\n{compare(run, rows)}\n")
    print(out.read_text())


if __name__ == "__main__":
    main()
