from __future__ import annotations

from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from textx.exceptions import TextXError, TextXSemanticError

from core import build
from core.cli import main
from core.data import projdsl


def test_requirement_ids_reject_unstable_names(monkeypatch):
    monkeypatch.setattr(projdsl, "get_location", lambda child: {"line": 1, "col": 1})

    with pytest.raises(TextXSemanticError, match="must start with a letter"):
        projdsl._check_stable_ids([SimpleNamespace(name="1FR-01")], "Requirement")


def test_refinement_cycle_is_rejected(monkeypatch):
    monkeypatch.setattr(projdsl, "get_location", lambda child: {"line": 1, "col": 1})
    parent = SimpleNamespace(name="FR-01", requirement=[])
    child = SimpleNamespace(name="FR-02", requirement=[parent])
    parent.requirement.append(child)

    with pytest.raises(TextXSemanticError, match="Refinement cycle"):
        projdsl._check_refinement_cycles([parent, child])


def test_legacy_requirement_enums_are_normalized():
    requirement = SimpleNamespace(
        status="DRAFT", priority="LOW", verificationMethod="ANALISYS",
        type="SUPORTABILITY", risk="LOW",
    )

    projdsl.apply_requirement_defaults(requirement)

    assert requirement.verificationMethod == "ANALYSIS"
    assert requirement.type == "SUPPORTABILITY"


def test_legacy_requirement_enum_spellings_still_parse(tmp_path):
    source = tmp_path / "Legacy.requirements"
    source.write_text(
        'ReqModel Legacy { has { Requirement "FR-01" { THE SYSTEM SHALL "respond"; '
        'verificationMethod ANALISYS type SUPORTABILITY } } }',
        encoding="utf-8",
    )

    requirement = build.load_model(source).has[0]

    assert requirement.verificationMethod == "ANALYSIS"
    assert requirement.type == "SUPPORTABILITY"


@pytest.mark.parametrize(
    "statement, expected",
    [
        ('THE SYSTEM SHALL "save the record";', "THE SYSTEM SHALL save the record"),
        (
            'WHEN "a card identifier is submitted", THE SYSTEM SHALL "authenticate the user";',
            "WHEN a card identifier is submitted, THE SYSTEM SHALL authenticate the user",
        ),
        ('WHILE "the door is open", THE SYSTEM SHALL "stop the motor";',
         "WHILE the door is open, THE SYSTEM SHALL stop the motor"),
        ('WHERE "remote access is enabled", THE SYSTEM SHALL "accept remote requests";',
         "WHERE remote access is enabled, THE SYSTEM SHALL accept remote requests"),
        ('IF "the sensor fails" THEN THE SYSTEM SHALL "report an error";',
         "IF the sensor fails THEN THE SYSTEM SHALL report an error"),
        (
            'WHERE "the feature is enabled", WHILE "the door is open", '
            'WHEN "a request arrives", THE SYSTEM SHALL "reject it";',
            "WHERE the feature is enabled, WHILE the door is open, "
            "WHEN a request arrives, THE SYSTEM SHALL reject it",
        ),
    ],
)
def test_ears_statements_parse_and_preserve_requirement_fields(tmp_path, statement, expected):
    source = tmp_path / "example.requirements"
    source.write_text(
        'ReqModel Example { has { Requirement "REQ_LOGIN_VALID" { '
        f'title "Login" {statement} status APPROVED priority HIGH '
        'verificationMethod TEST type FUNCTIONALITY author "Author" '
        '} } }',
        encoding="utf-8",
    )

    model = build.load_model(source)
    requirement = model.has[0]
    assert requirement.description == expected
    assert (requirement.title, requirement.status, requirement.priority) == ("Login", "APPROVED", "HIGH")
    assert (requirement.verificationMethod, requirement.type, requirement.author) == (
        "TEST", "FUNCTIONALITY", "Author"
    )


@pytest.mark.parametrize(
    "statement",
    [
        "",
        'description "free-form text"',
        'WHEN "an event" THE SYSTEM SHALL "respond";',
        'WHEN "an event", THE SYSTEM SHOULD "respond";',
        'IF "a fault" THE SYSTEM SHALL "respond";',
        'THE SYSTEM SHALL "respond"',
        'WHEN "", THE SYSTEM SHALL "respond";',
        'THE SYSTEM SHALL "   ";',
    ],
)
def test_invalid_ears_statements_are_rejected(tmp_path, statement):
    source = tmp_path / "invalid.requirements"
    source.write_text(f'ReqModel Example {{ has {{ Requirement "REQ-1" {{ {statement} }} }} }}')

    with pytest.raises(TextXError):
        build.load_model(source)


def test_requirements_build_emits_only_pdfs_without_plantuml(tmp_path, monkeypatch):
    source = tmp_path / "Example.requirements"
    source.write_text(
        'ReqModel Example { has { Requirement "REQ-1" { THE SYSTEM SHALL "respond"; } } }',
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    monkeypatch.setattr(
        "core.cli.render.find_plantuml_jar",
        lambda: pytest.fail("Requirements PDFs must not need PlantUML"),
    )

    result = CliRunner().invoke(
        main, ["build", str(source), "--out", str(out_dir), "--no-ocl"],
    )

    assert result.exit_code == 0, result.output
    assert {path.name for path in out_dir.iterdir()} == {"Example.pdf", "Example.srs.pdf"}
    assert "Example.requirements.puml" not in {path.name for path in out_dir.iterdir()}

    diagram = CliRunner().invoke(
        main, ["build", str(source), "--out", str(out_dir), "--no-ocl", "--output", "diagram"],
    )
    assert diagram.exit_code != 0
    assert "None of the selected output formats are supported" in diagram.output
