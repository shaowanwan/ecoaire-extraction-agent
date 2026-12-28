# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic>=1.0"]
# ///
"""Free checks on the real PDFs. A scripted stand-in replaces the model.

    uv run test_agent.py
"""
import contextlib
import inspect
import json
import unittest
from types import SimpleNamespace as NS

import anthropic

import prompts
import run_agent
import schemas
from paper import Paper, normalise
from record import Record

STUDIES = {
    p.stem: json.loads(p.read_text())
    for p in sorted((run_agent.ROOT / "data/studies").glob("*.json"))
}
PAPERS = {name: Paper(run_agent.ROOT / s["pdf"], s["page_offset"]) for name, s in STUDIES.items()}
if "baso2024" not in PAPERS:
    raise SystemExit("Set ECOAIRE_DATASET_ROOT to a dataset containing data/studies/baso2024.json and its PDF.")
BASO = PAPERS["baso2024"]


def passage_with(quote):
    return next([i] for i, text in BASO.passages.items() if normalise(quote) in normalise(text))


CLAIM_QUOTE = "these observations align with the ERH, but should be interpreted with caution"
COVER_QUOTE = "did not differ between native and invaded range (z = 0.80, P=0.43)"
HYPOTHESIS_QUOTE = (
    "Our hypothesis is that L. major has fewer natural enemies attacking it in the invaded range"
)
CAPTION = "Lagarosiphon major damage scale per site"

TESTS = dict(
    tests=[
        dict(
            id="T1",
            indicator="performance",
            question="Is cover higher?",
            comparison_type="HA",
            comparison="native vs invaded range",
            enemy_type="no_differentiation",
            design="observational",
            setting="field",
            replicates="",
            main=True,
            measure="cover",
            unit="site",
            scale="",
            enemies_only="not_applicable",
        )
    ]
)
SPECIES_QUOTE = "Lagarosiphon major"
STUDY = dict(
    taxa=["plants"],
    species=["Lagarosiphon major"],
    focal_species=1,
    continents=["africa", "australia_oceania"],
    habitat="freshwater",
    invasive_definition="",
    quotes=[],
    passages=passage_with(SPECIES_QUOTE),
)
CLAIM = dict(
    id="A1",
    kind="interpretation",
    stated_in="abstract",
    claim="The results fit the hypothesis.",
    quote=CLAIM_QUOTE,
    passages=passage_with(CLAIM_QUOTE),
)
RESULT = dict(
    id="E1",
    field="E",
    finding="Cover did not differ at site scale.",
    quote=COVER_QUOTE,
    passages=passage_with(COVER_QUOTE),
    claims=["A1"],
    shown_in=[],
    test="T1",
    measure="cover",
    comparison="native vs invaded range",
    direction="no_difference",
    statistic="P=0.43",
)
BACKGROUND = [
    dict(
        RESULT,
        id=f"{field}1",
        field=field,
        finding="Fewer enemies are expected.",
        quote=HYPOTHESIS_QUOTE,
        passages=passage_with(HYPOTHESIS_QUOTE),
        test="",
        measure="",
        comparison="",
        direction="not_applicable",
        statistic="",
    )
    for field in "HOC"
]
CONCLUSION = dict(
    claim_labels=[dict(id="A1", label="partly", based_on=["E1"], reason="r")],
    test_labels=[dict(id="T1", label="undecided", based_on=["E1"], reason="r")],
    not_reported=[],
    source_issues=[],
)


# Website quotation checks live in tests/test_passages.py. They use the same
# explicit table-row matching policy as the PDF highlighter.


class RecordChecks(unittest.TestCase):
    def setUp(self):
        self.record = Record(BASO)
        self.record.save_claim(**CLAIM)
        self.record.set_tests(**TESTS)
        self.record.save_study(**STUDY)

    def test_rejects_evidence_that_does_not_match_the_paper(self):
        for change in (
            dict(quote="cover was much higher in the invaded range"),
            dict(passages=["p1.1"]),
            dict(passages=["p99.1"]),
            dict(passages=[]),
            dict(statistic="P=0.01"),
            dict(finding="Cover was 99.9 % higher."),
            dict(test="T9"),
            dict(claims=["A9"]),
            dict(direction="not_applicable"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record.save_evidence(**{**RESULT, **change})
        self.record.save_evidence(**RESULT)

    def test_duplicate_test_ids_are_rejected(self):
        first = TESTS["tests"][0]
        with self.assertRaisesRegex(ValueError, "ids must be unique"):
            self.record.set_tests(tests=[first, dict(first, measure="biomass")])

    def test_finish_rechecks_deleted_claim_links(self):
        for item in BACKGROUND + [RESULT]:
            self.record.save_evidence(**item)
        self.record.save_claim(**dict(CLAIM, id="A2"))
        self.record.delete("A1")
        conclusion = dict(CONCLUSION, claim_labels=[dict(CONCLUSION["claim_labels"][0], id="A2")])
        with self.assertRaisesRegex(ValueError, "Unknown claims"):
            self.record.finish(**conclusion)

    def test_finish_needs_all_four_fields(self):
        self.record.save_evidence(**RESULT)
        with self.assertRaises(ValueError):
            self.record.finish(**CONCLUSION)

    def test_tests_are_split_when_results_differ(self):
        with self.assertRaises(ValueError):
            self.record.set_tests(tests=TESTS["tests"] * 2)
        for item in BACKGROUND:
            self.record.save_evidence(**item)
        self.record.save_evidence(**RESULT)
        self.record.save_evidence(**dict(RESULT, id="E2", direction="as_predicted"))
        mixed = dict(
            CONCLUSION,
            test_labels=[dict(id="T1", label="supported", based_on=["E1", "E2"], reason="r")],
        )
        with self.assertRaisesRegex(ValueError, "Split the test"):
            self.record.finish(**mixed)
        self.record.finish(
            **dict(mixed, test_labels=[dict(mixed["test_labels"][0], label="undecided")])
        )

    def test_counts_that_are_not_only_enemies_cannot_support(self):
        invertebrates = dict(
            TESTS["tests"][0],
            indicator="infestation",
            measure="invertebrate richness",
            enemies_only="partly",
        )
        with self.assertRaises(ValueError):
            self.record.set_tests(tests=[dict(invertebrates, enemies_only="not_applicable")])
        self.record.set_tests(tests=[invertebrates])
        for item in BACKGROUND:
            self.record.save_evidence(**item)
        self.record.save_evidence(**dict(RESULT, direction="as_predicted"))
        with self.assertRaisesRegex(ValueError, "not enemies"):
            self.record.finish(
                **dict(
                    CONCLUSION,
                    test_labels=[dict(id="T1", label="supported", based_on=["E1"], reason="r")],
                )
            )

    def test_tests_get_the_expert_code(self):
        self.assertEqual(self.record.tests["T1"]["code"], "P HA")
        damage = dict(
            TESTS["tests"][0], indicator="damage", comparison_type="AN", enemy_type="specialists"
        )
        infestation = dict(
            TESTS["tests"][0],
            id="T2",
            indicator="infestation",
            enemies_only="yes",
            measure="herbivores",
        )
        self.record.set_tests(tests=[damage, infestation])
        self.assertEqual([t["code"] for t in self.record.tests.values()], ["ANDs", "HAI"])
        with self.assertRaisesRegex(ValueError, "Numbers not found"):
            self.record.set_tests(tests=[dict(damage, replicates="977 sites")])

    def test_some_test_addresses_the_stated_aim(self):
        with self.assertRaisesRegex(ValueError, "aim"):
            self.record.set_tests(tests=[dict(TESTS["tests"][0], main=False)])

    def test_study_is_checked_against_the_paper(self):
        for change in (
            dict(species=["Elodea canadensis"]),
            dict(focal_species=2),
            dict(invasive_definition="species that spread fast and far"),
            dict(quotes=["not in the paper at all"]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.record.save_study(**{**STUDY, **change})

    def test_finish_needs_the_study(self):
        self.record.study = None
        for item in BACKGROUND:
            self.record.save_evidence(**item)
        self.record.save_evidence(**RESULT)
        with self.assertRaisesRegex(ValueError, "save_study"):
            self.record.finish(**CONCLUSION)

    def test_table_rows(self):
        table = dict(id="TAB1", page=6, title="t", columns=["Group", "Sites", "Count/kg"])
        self.record.save_table(**table, rows=[["H. lagarosiphon", "8", "15.5"]])
        self.assertEqual(self.record.tables["TAB1"]["rows_to_check"], [])
        self.record.save_table(**table, rows=[["Thrips", "8", "15.5"]])  # values from another row
        self.assertEqual(self.record.tables["TAB1"]["rows_to_check"], ["Thrips"])
        with self.assertRaises(ValueError):
            self.record.save_table(**table, rows=[["Thrips", "77", "1"]])

    def test_figure_values_are_not_estimated(self):
        figure = dict(
            id="FIG1",
            caption=CAPTION,
            passages=passage_with(CAPTION),
            x_axis="site",
            y_axis="damage",
        )
        self.record.save_figure(**figure, pattern="Damage varies among sites.")
        with self.assertRaises(ValueError):
            self.record.save_figure(**figure, pattern="About 3.77 at one site.")

    def test_format(self):
        for change in (dict(direction="up"), dict(claims="A1"), dict(extra="x")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                schemas.check_format({**RESULT, **change}, schemas.EVIDENCE)
        schemas.check_format(RESULT, schemas.EVIDENCE)


class FakeClient:
    """Plays the scripted tool calls. Its reviewer objects to one finding and gives every claim the same label."""

    def __init__(self, turns, bad_finding=None, claim_label="partly"):
        self.turns, self.bad_finding, self.claim_label = iter(turns), bad_finding, claim_label
        self.requests, self.reviewed = [], []
        self.beta = NS(messages=NS(stream=self.stream))

    @contextlib.contextmanager
    def stream(self, **request):
        self.requests.append(request)
        usage = NS(
            input_tokens=1000,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            output_tokens=100,
        )
        content = (
            self.review(request)
            if request["system"] == prompts.REVIEWER
            else [
                NS(type="tool_use", id=f"{len(self.requests)}-{i}", name=name, input=args)
                for i, (name, args) in enumerate(next(self.turns))
            ]
        )
        yield NS(get_final_message=lambda: NS(stop_reason="end_turn", usage=usage, content=content))

    def review(self, request):
        asked = json.loads(request["messages"][0]["content"])
        self.reviewed.append([x["id"] for x in asked["evidence"] + asked["claims"]])
        answer = dict(
            evidence=[
                dict(id=x["id"], ok=x["finding"] != self.bad_finding, problem="p")
                for x in asked["evidence"]
            ],
            claims=[dict(id=x["id"], label=self.claim_label, reason="r") for x in asked["claims"]],
        )
        return [NS(type="text", text=json.dumps(answer))]


class AgentLoop(unittest.TestCase):
    TURNS = [
        [
            ("save_claim", CLAIM),
            ("set_tests", TESTS),
            ("save_study", STUDY),
            ("save_evidence", dict(RESULT, passages=["p1.1"])),
        ],
        [("save_evidence", RESULT), *(("save_evidence", item) for item in BACKGROUND)],
        [
            ("search_paper", dict(query="cover differ site scale")),
            ("view_page", dict(page=5)),
            ("no_such_tool", {}),
        ],
        [("finish", CONCLUSION)],
    ]

    def run_agent(self, turns, **reviewer):
        client = FakeClient(turns, **reviewer)
        agent = run_agent.Agent(run_agent.Model(client), BASO)
        with contextlib.redirect_stdout(None):
            self.assertEqual(agent.run(max_cost=1), "finished")
        return agent, client

    def test_without_problems_one_review_is_enough(self):
        agent, client = self.run_agent(self.TURNS)
        self.assertEqual(
            [t["rejected"] for t in agent.trace],
            [False, False, False, True] + [False] * 6 + [True, False],
        )
        self.assertIn(passage_with(COVER_QUOTE)[0], agent.trace[8]["output"])
        self.assertEqual(client.reviewed, [["E1", "H1", "O1", "C1", "A1"]])
        self.assertEqual(agent.reviewer.flags(), [])

    def test_only_corrections_are_reviewed_again(self):
        correction = [("save_evidence", dict(BACKGROUND[2], finding="Corrected."))]
        agent, client = self.run_agent(
            self.TURNS + [correction, [("finish", CONCLUSION)]],
            bad_finding="Fewer enemies are expected.",
        )
        self.assertEqual(
            client.reviewed[1], ["C1", "A1"]
        )  # the claim is linked to the corrected item
        self.assertEqual(
            agent.reviewer.flags(), ["H1", "O1"]
        )  # errors that were not corrected stay visible

    def test_disagreement_about_a_claim_is_flagged_and_not_sent_back(self):
        agent, client = self.run_agent(self.TURNS, claim_label="supported")
        self.assertEqual(len(client.reviewed), 1)
        self.assertEqual(agent.reviewer.flags(), ["A1"])
        self.assertEqual(
            agent.reviewer.disputes["A1"], [dict(agent="partly", reviewer="supported", reason="r")]
        )

    def test_sdk_accepts_our_parameters(self):
        _, client = self.run_agent(self.TURNS)
        accepted = inspect.signature(
            anthropic.Anthropic(api_key="unused").beta.messages.stream
        ).parameters
        for request in client.requests:
            self.assertLessEqual(set(request), set(accepted))


if __name__ == "__main__":
    unittest.main()
