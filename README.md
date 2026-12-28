# EcoAIRE extraction agent

A Python experiment for extracting claims and evidence from papers on the enemy
release hypothesis. This is separate from the [EcoAIRE evidence-explorer website](https://shaowanwan.github.io/ecoaire-submission/).
The applicant developed the extraction workflow with AI assistance. It is not a
validated replacement for reading and reviewing the papers.

## How the agent works

The agent extracts claims, tests and H–O–C–E evidence from scientific papers into
source-linked records.

The prompt guides six stages: identifying claims, describing the study and its
tests, collecting evidence, checking for omitted findings, checking consistency,
and submitting the record. Within these stages, the model chooses which tools to
call and how to revise its records. This stage order is prompt guidance, not a
sequence enforced by the runner. Python executes the tools, checks the records
and triggers a separate model review when the agent requests completion.

| Component | Current implementation |
| --- | --- |
| Input | Full PDF and numbered text passages |
| Model decisions | Which passages to search, pages to inspect and records to save or revise |
| Program checks | Record structure, quotation matches, numerical-string presence, reference consistency and completion requirements |
| Review | A separate model call checks evidence and flags disagreements; review feedback can prompt corrections |
| Output | Structured draft JSON, tool-call traces and review flags for human inspection |

These checks establish neither scientific correctness nor superior extraction
accuracy. The agent's test labels are not automatically used as website RQ labels.
Human review and website editing are separate steps.

## Tools and external dependencies

The model receives tool descriptions and requests calls; the Python runner
validates their arguments, executes the functions and returns tool results.
This uses direct tool calling, without an MCP server.

| Layer | Implementation | Role |
| --- | --- | --- |
| Model service | Anthropic API via the Python SDK | Extraction and a separate review call |
| Model-selectable tools | `search_paper`, `view_page`, record-saving tools, `delete_item`, `finish` | Search the supplied paper, inspect pages and assemble a checked record |
| Local PDF programs | Poppler `pdftotext` and `pdftoppm`, invoked by `paper.py` | Extract page text and render page images; text extraction runs during initialization, while `view_page` requests rendering |

Paper search is local keyword matching. The current agent does not search the web
or query an external literature database. Only live model runs require API access.

## Setup and input

Requires Python 3.10+, uv, and Poppler (`pdftotext`, `pdftoppm`).
Install Poppler with `brew install poppler` on macOS or your system package manager.
The script dependencies are pinned in the accompanying `.py.lock` files.

Supply a dataset directory containing `data/studies/<study-id>.json` and its PDFs.
The live extractor reads only `pdf` and `page_offset` from the study JSON. A minimal
record looks like this (set the offset for your article):

```json
{"pdf": "docs/article.pdf", "page_offset": 0}
```

Paths in `pdf` are resolved against the dataset directory. Existing EcoAIRE data
can be used without copying its PDFs into this project:

```sh
export ECOAIRE_DATASET_ROOT="$(cd ../ecoaire-submission && pwd)"
uv run --locked test_agent.py
```

The 17 existing tests use a scripted model client: no API requests or API key.
They include checks against the real Baso PDF and therefore require the EcoAIRE
dataset; they are not dataset-free unit tests. Missing inputs produce an explicit
setup message. The website has its own independent test suite.

## Live extraction

Set `ANTHROPIC_API_KEY` in your environment, then select a model your account supports:

```sh
uv run --locked run_agent.py sheath2015 \
  --dataset-root ../ecoaire-submission \
  --model YOUR_MODEL_ID --max-cost 1.5
```

Live runs transmit paper content to Anthropic and incur charges. `--max-cost` is
an estimated threshold checked between calls, not a hard spending cap. Historical
model settings and price estimates may need updating; no live API run was used
to verify this separation.

Output is written to this project's `data/agent_runs/<study-id>.json`, even when
an extraction stops with an error. Re-running a study replaces its draft file.
Existing local runs are retained here but ignored by Git. Neither these outputs
nor this project are automatically published with the website.

## Files

| File | Responsibility |
| --- | --- |
| `run_agent.py` | Model/tool loop, review, cost tracking and draft output |
| `prompts.py` | Extraction and review instructions |
| `schemas.py` | Tool definitions and input validation |
| `paper.py` | PDF text, passages and page images |
| `record.py` | Record consistency and evidence checks |
| `paths.py` | Configurable input dataset and independent output location |
| `test_agent.py` | Scripted-client and real-PDF regression checks |
| `show_trace.py` | Render a local run's stored trace for review |
| `compare_expert.py` | Compare a draft with the Hi Knowledge sheet; requires `data/derived/ER_1.csv` and study citations in the input dataset |

## Website relationship

The [EcoAIRE website repository](https://github.com/shaowanwan/ecoaire-submission)
contains the edited evidence, PDF viewer, interactive map and exports.
It does not import this agent or need an API key. Both projects are linked by
an explicit input path, not by a runtime dependency.

To reproduce the checks, clone the website alongside this repository:

```sh
git clone https://github.com/shaowanwan/ecoaire-submission.git ../ecoaire-submission
export ECOAIRE_DATASET_ROOT="$(cd ../ecoaire-submission && pwd)"
uv run --locked test_agent.py
```

## Future work

The current workflow was developed for knowledge extraction from three selected papers. It has not yet been optimized for token usage across repeated runs or systematically evaluated for effectiveness and stability during long-running tasks. Future work will focus on making the workflow reusable across a larger literature collection.

| Direction | Planned development | Purpose |
|---|---|---|
| **Paper knowledge index** | Link papers, claims, H–O–C–E records and source passages through stable identifiers and searchable metadata. | Support targeted retrieval and cross-paper comparison, reducing the need to repeatedly process entire papers. |
| **Evidence-linked Wiki** | Build browsable pages for papers, hypotheses and concepts, with summaries linked to original passages. | Make extracted knowledge easier to explore and update while preserving differing definitions and findings. |
| **Review memory** | Store human-approved corrections, terminology mappings and unresolved questions with their sources and scope. | Reuse review experience across tasks and reduce repeated mistakes and unnecessary model calls. |
| **Formal representation and consistency checking** | Represent claims and evidence relationships explicitly; check references, comparison groups, measures and conclusion scope. | Detect structural inconsistencies and explore verification of workflow rules, rather than treating these checks as proof of scientific conclusions. |

Evaluation should compare extraction quality, token usage, API cost and human review time across additional papers. Longer tasks should also be assessed for completion rates, error recovery and consistency after resuming interrupted runs.
