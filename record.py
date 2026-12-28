"""The evidence record of one paper. Every item is checked against the paper before it is saved."""

from paper import normalise, numbers


class Rejected(ValueError):
    """The item does not match the paper or the record. The message tells the model what to correct."""


class Record:
    """Saving an item again with the same id replaces it."""

    def __init__(self, paper):
        self.paper = paper
        self.claims, self.tests, self.evidence, self.tables, self.figures = {}, {}, {}, {}, {}
        self.study = None  # set by save_study
        self.conclusion = None  # set by finish

    def set_tests(self, tests):
        if len({test["id"] for test in tests}) != len(tests):
            raise Rejected("Test ids must be unique; duplicate ids would overwrite a test.")
        keys = [
            (t["indicator"], t["measure"], t["comparison"], t["unit"], t["scale"]) for t in tests
        ]
        if len(set(keys)) < len(keys):
            raise Rejected(
                "Two tests have the same indicator, measure, comparison, unit and scale. Merge them."
            )
        for t in tests:
            if (t["indicator"] == "infestation") == (t["enemies_only"] == "not_applicable"):
                raise Rejected(
                    f"{t['id']}: enemies_only is yes or partly for indicator infestation, and not_applicable "
                    "otherwise."
                )
            self._check_numbers(t["replicates"], self.paper.text_of(list(self.paper.passages)))
        if not any(t["main"] for t in tests):
            raise Rejected(
                "Mark the tests of the hypothesis the authors state as their aim with main true."
            )
        self.tests = {t["id"]: dict(t, code=hik_code(t)) for t in tests}

    def save_study(self, **study):
        for quote in study["quotes"]:
            self._check_quote(quote, study["passages"])
        text = normalise(self.paper.text_of(study["passages"]))
        missing = [name for name in study["species"] if normalise(name) not in text]
        if missing:
            raise Rejected(
                f"Species not found in these passages: {missing}. Copy the names as printed."
            )
        if study["focal_species"] != len(study["species"]):
            raise Rejected("focal_species must be the number of species listed.")
        if study["invasive_definition"] and normalise(study["invasive_definition"]) not in text:
            raise Rejected(
                "Quote the definition of 'invasive' word for word from these passages, or leave it empty."
            )
        self.study = study

    def save_claim(self, **claim):
        self._check_quote(claim["quote"], claim["passages"])
        self._store(self.claims, claim)

    def save_evidence(self, **item):
        passages = item["passages"]
        self._check_quote(item["quote"], passages)
        self._check_numbers(item["finding"], self.paper.text_of(passages))
        self._check_numbers(item["statistic"], item["quote"])
        self._check_ids(item["claims"], self.claims, "claims")
        self._check_ids(item["shown_in"], {**self.tables, **self.figures}, "tables or figures")
        if item["field"] == "E":
            self._check_ids([item["test"]], self.tests, "test")
            if not item["measure"] or item["direction"] == "not_applicable":
                raise Rejected("An E item needs a measure and a direction.")
        self._store(self.evidence, item)

    def save_table(self, **table):
        if any(len(row) != len(table["columns"]) for row in table["rows"]):
            raise Rejected("Every row needs one cell per column.")
        self._check_numbers(
            " ".join(cell for row in table["rows"] for cell in row),
            self.paper.page_text(table["page"]),
        )
        table["rows_to_check"] = [
            row[0] for row in table["rows"] if not self._on_one_line(row, table["page"])
        ]
        self._store(self.tables, table)

    def save_figure(self, **figure):
        self._check_quote(figure["caption"], figure["passages"])
        page = self.paper.printed_pages(figure["passages"])[0] - self.paper.page_offset
        self._check_numbers(
            figure["pattern"], self.paper.page_text(page)
        )  # no values estimated from the drawing
        self._store(self.figures, figure)

    def delete(self, id):
        for items in (self.claims, self.evidence, self.tables, self.figures):
            if items.pop(id, None):
                return
        raise Rejected(f"No item {id}.")

    def finish(self, **conclusion):
        """Accept the conclusion only if every claim and every test has one label that rests on saved evidence."""
        missing = [f for f in "HOCE" if not any(e["field"] == f for e in self.evidence.values())]
        missing += [] if self.claims else ["claims"]
        missing += [] if self.study else ["study (save_study)"]
        if missing:
            raise Rejected(f"Nothing saved yet for: {missing}.")
        # Items can be deleted or tests replaced after evidence was saved.
        # Revalidate links at finish, not only at the initial save.
        for item in self.evidence.values():
            self._check_ids(item["claims"], self.claims, "claims")
            self._check_ids(item["shown_in"], {**self.tables, **self.figures}, "tables or figures")
            if item["field"] == "E":
                self._check_ids([item["test"]], self.tests, "test")
        self._check_labels(conclusion["claim_labels"], self.claims, lambda claim: self.evidence)
        self._check_labels(
            conclusion["test_labels"],
            self.tests,
            lambda test: [
                i for i, e in self.evidence.items() if e["field"] == "E" and e["test"] == test
            ],
        )
        for x in conclusion["test_labels"]:
            if (
                x["label"] in ("supported", "questioned")
                and self.tests[x["id"]]["enemies_only"] == "partly"
            ):
                raise Rejected(
                    f"{x['id']}: the count includes organisms that are not enemies, so it cannot support or "
                    "question release from enemies. Label it undecided."
                )
            directions = {self.evidence[i]["direction"] for i in x["based_on"]} - {"unclear"}
            if x["label"] in ("supported", "questioned") and len(directions) > 1:
                raise Rejected(
                    f"{x['id']}: its results point different ways ({', '.join(sorted(directions))}). "
                    "Split the test by measure, unit or scale, or label it undecided."
                )
        self.conclusion = conclusion

    def linked_evidence(self, claim):
        """Evidence that was linked to the claim, or that its label rests on."""
        used = next(
            (x["based_on"] for x in self.conclusion["claim_labels"] if x["id"] == claim), []
        )
        return {i: e for i, e in self.evidence.items() if i in used or claim in e["claims"]}

    def _store(self, items, item):
        pages = (
            self.paper.printed_pages(item["passages"])
            if "passages" in item
            else [item["page"] + self.paper.page_offset]
        )
        items[item["id"]] = dict(item, printed_pages=pages)

    def _check_quote(self, quote, passages):
        if normalise(quote) not in normalise(self.paper.text_of(passages)):
            raise Rejected("This quote is not in these passages. Copy it word for word.")
        if len(quote.split()) < 5:
            raise Rejected("Quote at least five words.")

    @staticmethod
    def _check_numbers(text, source):
        """One-digit numbers are ignored: they are often written as words or belong to symbols such as χ²1."""
        missing = {n for n in numbers(text) if len(n) > 1} - set(numbers(source))
        if missing:
            raise Rejected(
                f"Numbers not found: {sorted(missing)}. Numbers in a finding must be in its passages, "
                "test statistics must be in the quote, and other numbers on the page."
            )

    @staticmethod
    def _check_ids(ids, known, name):
        unknown = [i for i in ids if i not in known]
        if unknown:
            raise Rejected(f"Unknown {name}: {unknown}. Saved so far: {list(known)}.")

    def _check_labels(self, labels, known, allowed_evidence):
        if sorted(x["id"] for x in labels) != sorted(known):
            raise Rejected(f"Give exactly one label for each of {list(known)}.")
        for x in labels:
            self._check_ids(x["based_on"], allowed_evidence(x["id"]), f"evidence for {x['id']}")
            if not x["based_on"] and x["label"] != "not_tested":
                raise Rejected(f"{x['id']}: name the evidence, or use not_tested.")

    def _on_one_line(self, row, page):
        """True if the row name and all its numbers stand on one printed line, so values are not mixed up."""
        return any(
            normalise(row[0]) in normalise(line)
            and set(numbers(" ".join(row))) <= set(numbers(line))
            for line in self.paper.lines[page - 1]
        )


def hik_code(test):
    """The sub-hypothesis code of the Hi Knowledge expert sheet, e.g. HAI or 'P HA'. None for the causal link."""
    if test["indicator"] == "link":
        return None
    enemies = {"specialists": "s", "generalists": "g", "no_differentiation": ""}[test["enemy_type"]]
    if test["indicator"] == "performance":
        return f"P {test['comparison_type']}{enemies}"
    return f"{test['comparison_type']}{test['indicator'][0].upper()}{enemies}"
