"""Formats of the record and of the tools, as JSON Schema."""


def text(description=""):
    return {"type": "string", "description": description}


def choice(*values, description=""):
    return {"type": "string", "enum": list(values), "description": description}


def list_of(items, description=""):
    return {"type": "array", "items": items, "description": description}


def obj(**properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


PAGE = {"type": "integer", "description": "PDF page number, starting at 1."}
QUOTE = text("Copied word for word from these passages.")
PASSAGES = list_of(text(), "Ids of the passages that contain the quote and its context, e.g. p3.2.")
CLAIM_LABEL = choice("supported", "partly", "contradicted", "not_tested")
TEST_LABEL = choice("supported", "undecided", "questioned", "not_tested")

CLAIM = obj(
    id=text("A1, A2, ..."),
    kind=choice("hypothesis", "result", "interpretation"),
    stated_in=choice("abstract", "introduction", "discussion", "conclusion"),
    claim=text("What the authors say, in one plain sentence."),
    quote=QUOTE,
    passages=PASSAGES,
)
# The fields of a test follow the Hi Knowledge expert sheet for enemy release (data/Hi-K_Enemy_release.xlsx), so that
# a test can be given the sheet's sub-hypothesis code and compared with the experts' row. Columns are named in brackets.
TEST = obj(
    id=text("T1, T2, ..."),
    indicator=choice(
        "infestation",
        "damage",
        "performance",
        "link",
        description=(
            "Indicator for enemy release (column H). infestation: presence, number or diversity of enemies. damage: harm "
            "they do to the host. performance: growth, abundance or fitness of the introduced species. link: whether "
            "fewer enemies cause better performance. link is not in the expert sheet."
        ),
    ),
    question=text(),
    comparison_type=choice(
        "HA",
        "AN",
        "INi",
        "A",
        description=(
            "Which species are compared (column G). HA: aliens in their native and invaded range. AN: aliens and natives, "
            "in the same area. INi: invasive and non-invasive aliens. A: only aliens, e.g. with and without enemies."
        ),
    ),
    comparison=text(
        "Which groups are compared, in the paper's words, e.g. native and invaded range."
    ),
    enemy_type=choice(
        "specialists",
        "generalists",
        "no_differentiation",
        description=(
            "Release of which kind of enemies (column I). Use specialists or generalists only if this test counts that "
            "kind alone."
        ),
    ),
    design=choice(
        "experimental", "observational", description="Experimental or observational (column AI)."
    ),
    setting=choice(
        "lab", "enclosure", "field", description="Where the data come from (column AJ)."
    ),
    replicates=text(
        "Independent replicates per group for this test, as the paper gives them, e.g. '10 native and 11 "
        "introduced populations' (columns AK, AL). If the groups differ in data source or sampling effort, "
        "describe each, e.g. 'native range: 10 published studies; introduced range: 1 survey'. Do not judge "
        "whether this biases the result."
    ),
    main={
        "type": "boolean",
        "description": (
            "true if the test addresses the hypothesis the authors state as the aim of the study, in the title or the "
            "aims. false for further tests the paper reports, e.g. a split by kind of enemy or a second comparison."
        ),
    },
    measure=text("What is measured, e.g. wet biomass or parasite species per population."),
    unit=text("What one data point is, e.g. fish species, population, site or quadrat."),
    scale=text("The spatial or sampling scale if the study uses more than one, otherwise empty."),
    enemies_only=choice(
        "yes",
        "partly",
        "not_applicable",
        description=(
            "For indicator infestation: yes if only enemies are counted, partly if the count also includes organisms that "
            "are not enemies, such as all invertebrates on a plant. not_applicable for the other indicators."
        ),
    ),
)
TAXA = (
    "plants",
    "algae",
    "fungi",
    "crustaceans",
    "insects",
    "molluscs",
    "other_invertebrates",
    "fishes",
    "amphibians",
    "reptiles",
    "birds",
    "mammals",
    "bacteria_or_viruses",
)
CONTINENTS = (
    "north_america",
    "south_america",
    "europe",
    "asia",
    "australia_oceania",
    "africa",
    "antarctica",
)
STUDY = obj(
    taxa=list_of(
        choice(*TAXA), "Taxonomic group of the introduced species studied (columns J to Y)."
    ),
    species=list_of(
        text(), "Scientific names of the introduced species studied, as printed (column Z)."
    ),
    focal_species={
        "type": "integer",
        "description": "Number of introduced species studied (column AM).",
    },
    continents=list_of(
        choice(*CONTINENTS), "Continents where the data were collected (columns AA to AG)."
    ),
    habitat=choice("freshwater", "terrestrial", "marine", description="Column AH."),
    invasive_definition=text(
        "How the paper defines 'invasive', quoted, or empty if it gives no definition (column AN)."
    ),
    quotes=list_of(
        text(), "Passages copied word for word that show the species, places and definition."
    ),
    passages=PASSAGES,
)
EVIDENCE = obj(
    id=text("Field letter and number: H1, O1, C1, E1, ..."),
    field=choice("H", "O", "C", "E"),
    finding=text(
        "One plain sentence with one fact or one result. Save a second item for a second result."
    ),
    quote=QUOTE,
    passages=PASSAGES,
    claims=list_of(
        text(),
        "Ids of the author claims this bears on, for or against. Empty if the claims leave it out.",
    ),
    shown_in=list_of(text(), "Ids of saved tables or figures that show it."),
    test=text("E only: id of the test. Otherwise empty."),
    measure=text("E only: what was measured. Otherwise empty."),
    comparison=text("E only: which groups were compared. Otherwise empty."),
    direction=choice("as_predicted", "opposite", "no_difference", "unclear", "not_applicable"),
    statistic=text("E only: the reported test result, or empty if none."),
)
TABLE = obj(
    id=text("TAB1, TAB2, ..."),
    page=PAGE,
    title=text(),
    columns=list_of(text()),
    rows=list_of(list_of(text()), "Cells as printed."),
)
FIGURE = obj(
    id=text("FIG1, FIG2, ..."),
    caption=text("Caption text, word for word."),
    passages=PASSAGES,
    x_axis=text(),
    y_axis=text(),
    pattern=text("What the figure shows. Do not estimate values."),
)
CONCLUSION = obj(
    claim_labels=list_of(
        obj(id=text(), label=CLAIM_LABEL, based_on=list_of(text(), "Evidence ids."), reason=text()),
        "One entry per saved claim.",
    ),
    test_labels=list_of(
        obj(
            id=text(),
            label=TEST_LABEL,
            based_on=list_of(text(), "Ids of E items of this test."),
            reason=text(),
        ),
        "One entry per test.",
    ),
    not_reported=list_of(
        text(), "Information a reader needs to judge the hypothesis but the paper does not give."
    ),
    source_issues=list_of(
        text(), "Places where the paper disagrees with itself, with both values and passage ids."
    ),
)
REVIEW = obj(
    evidence=list_of(obj(id=text(), ok={"type": "boolean"}, problem=text())),
    claims=list_of(obj(id=text(), label=CLAIM_LABEL, reason=text())),
)

TOOLS = {
    "search_paper": ("Find passages that contain all the given words.", obj(query=text())),
    "view_page": (
        "See one PDF page as a larger image, to check a figure or a table.",
        obj(page=PAGE),
    ),
    "set_tests": (
        "List the separate tests the study makes. A different measure, comparison, unit or scale is a "
        "different test. Call again to change the list.",
        obj(tests=list_of(TEST)),
    ),
    "save_study": (
        "Save what the study is about: species, places and habitat. Call again to change it.",
        STUDY,
    ),
    "save_claim": ("Save one claim the authors make.", CLAIM),
    "save_table": ("Save a table, or its relevant rows, that bears on the hypothesis.", TABLE),
    "save_figure": ("Save a figure that bears on the hypothesis.", FIGURE),
    "save_evidence": (
        "Save one item from the body of the paper and link it to the claims it bears on.",
        EVIDENCE,
    ),
    "delete_item": ("Delete a saved item.", obj(id=text())),
    "finish": (
        "Label every claim and every test. A reviewer then compares the evidence with the passages. If it reports "
        "errors, go back to the passages, correct real errors, keep what the passages support, and call finish again.",
        CONCLUSION,
    ),
}
TOOL_LIST = [
    dict(name=name, description=description, input_schema=schema)
    for name, (description, schema) in TOOLS.items()
]


def check_format(value, schema, where="input"):
    """Together the schemas are too large for the API's strict mode, so the format is checked here."""
    kind = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}[
        schema["type"]
    ]
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ValueError(f"{where} must be of type {schema['type']}.")
    if kind is dict:
        if set(value) != set(schema["properties"]):
            raise ValueError(f"{where} needs exactly these fields: {list(schema['properties'])}.")
        for key, part in value.items():
            check_format(part, schema["properties"][key], f"{where}.{key}")
    elif kind is list:
        for i, part in enumerate(value):
            check_format(part, schema["items"], f"{where}[{i}]")
    elif "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{where} must be one of {schema['enum']}.")
