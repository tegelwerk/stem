from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tegel_stem import ontology as ont

PETIOLE = Path(__file__).parents[1] / "ontologies" / "petiole-anatomy" / "0.1.0.yaml"


@pytest.fixture(scope="module")
def onto() -> ont.Ontology:
    return ont.load(PETIOLE)


def test_petiole_file_is_valid(onto) -> None:
    assert onto.key == "petiole-anatomy@0.1.0"
    assert onto.terms["phloem"].xref == "PO:0005417"
    assert onto.ancestors("sieve_tube_element") == ["sieve_tube", "phloem", "vascular_bundle",
                                                    "vascular_system", "petiole"]  # fmt: skip


def test_validator_catches_problems() -> None:
    data = yaml.safe_load(PETIOLE.read_text())
    data["terms"][1]["parents"] = ["nope"]
    data["terms"][2]["xref"] = "PO:0005417"  # duplicates phloem's xref
    data["terms"][3]["spoken"] = ["phloem"]  # duplicates a form
    data["terms"].append(
        {"id": "x", "label": "x", "xref": None, "level": "tissue", "spoken": ["x"]}
    )
    errs = " | ".join(ont.validate(data))
    for frag in (
        "unknown parent",
        "PO:0005417 also used by",
        "form 'phloem' also belongs to",
        "needs a note",
    ):
        assert frag in errs


def test_prompt_has_core_terms_not_mishearings(onto) -> None:
    p = ont.transcription_prompt(onto)
    assert "phloem" in p and "xylem" in p and "collenchyma" in p
    assert "flo-am" not in p.lower() and "background" not in p
    assert len(p) <= 600


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Label this region as Flo-Am.", [("phloem", "misheard")]),
        (
            "these are xylem vessels and that is phloem",
            [("xylem_vessel", "exact"), ("phloem", "exact")],
        ),
        (
            "probably a raffide bundle in an idioblast",
            [("raphide", "misheard"), ("idioblast", "exact")],
        ),
        ("this is collenchima", [("collenchyma", "fuzzy")]),
        ("the leaf stalk epidermis", [("petiole", "exact"), ("epidermis", "exact")]),
        ("tyloses blocking the vessel", [("tylosis", "exact"), ("xylem_vessel", "exact")]),
        ("move the stage to the left", []),
    ],
)
def test_find_terms(onto, text, expected) -> None:
    got = [(m.term, m.method) for m in ont.find_terms(onto, text)]
    assert got == expected
