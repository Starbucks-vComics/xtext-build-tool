from __future__ import annotations

import pytest
from click.testing import CliRunner

from core import build
from core.cli import main
from core.latex import hazards_table, latex_escape, requirements_table


@pytest.mark.parametrize(
    "text, expected",
    [
        ("REQ_LOGIN", r"REQ\_LOGIN"),
        ("A & B", r"A \& B"),
        ("100%", r"100\%"),
        ("a\\b", r"a\textbackslash{}b"),
        ("{x}", r"\{x\}"),
        ("~^$#", r"\textasciitilde{}\textasciicircum{}\$\#"),
        (None, ""),
    ],
)
def test_latex_escape(text, expected):
    assert latex_escape(text) == expected


MODEL = """
ReqModel Demo {
    metadata { title "Demo & Co Requirements" }
    has {
        Requirement "REQ_PARENT" {
            title "Parent"
            WHEN "a user acts", THE SYSTEM SHALL "respond within 100% of cases";
            priority HIGH
            requirement ("REQ_CHILD")
            mitigates ("H_DEMO_0001")
        },
        Requirement "REQ_CHILD" {
            THE SYSTEM SHALL "log the action";
            verificationMethod TEST
        }
    }
    hazards {
        Hazard "H_DEMO_0001" {
            description "Data is lost & not recovered"
            risk { description "Records are lost" likelihood LOW severity CRITICAL }
        },
        Hazard "H_DEMO_0002" {
            description "Unmitigated hazard"
            risk { description "Minor delay" likelihood HIGH severity MINOR }
        }
    }
}
"""


def test_requirements_table_contains_rows(tmp_path):
    source = tmp_path / "Demo.requirements"
    source.write_text(MODEL, encoding="utf-8")

    table = requirements_table(build.load_model(source))

    assert r"\begin{longtable}" in table and r"\end{longtable}" in table
    assert r"\caption{Demo \& Co Requirements}\label{tab:req:Demo}" in table
    assert r"\mbox{\texttt{REQ\_PARENT}}" in table
    assert r"\mbox{\texttt{REQ\_CHILD}}" in table
    assert r"WHEN a user acts, THE SYSTEM SHALL respond within 100\% of cases" in table
    assert r"\textbf{Refined by:} \mbox{REQ\_CHILD}" in table
    assert r"\textbf{Refines:} \mbox{REQ\_PARENT}" in table


def test_empty_model_has_placeholder_row(tmp_path):
    source = tmp_path / "Empty.requirements"
    source.write_text("ReqModel Empty { }", encoding="utf-8")

    table = requirements_table(build.load_model(source))

    assert "No requirements defined." in table
    assert "No hazards defined." in hazards_table(build.load_model(source))


def test_requirement_attributes_list_mitigated_hazards(tmp_path):
    source = tmp_path / "Demo.requirements"
    source.write_text(MODEL, encoding="utf-8")

    table = requirements_table(build.load_model(source))

    assert r"\textbf{Risk:}" not in table
    assert r"\textbf{Priority:} High" in table
    assert r"\textbf{Type:} Functionality" in table
    assert r"\textbf{Verification:} Test" in table
    assert r"\textbf{Mitigates:} \mbox{H\_DEMO\_0001}" in table


def test_hazards_table_lists_mitigating_requirements(tmp_path):
    source = tmp_path / "Demo.requirements"
    source.write_text(MODEL, encoding="utf-8")

    table = hazards_table(build.load_model(source))

    assert r"\caption{Demo \& Co Hazards}\label{tab:haz:Demo}" in table
    assert r"Data is lost \& not recovered" in table
    assert (r"Records are lost \newline \textbf{Likelihood:} Low"
            r" \newline \textbf{Severity:} Critical") in table
    rows = [line for line in table.splitlines() if "DEMO" in line and "&" in line]
    assert rows[0].endswith(r"\mbox{REQ\_PARENT} \\")
    assert rows[1].endswith(r"-- \\")


def test_build_latex_output(tmp_path):
    source = tmp_path / "Demo.requirements"
    source.write_text(MODEL, encoding="utf-8")
    out = tmp_path / "out"

    result = CliRunner().invoke(
        main, ["build", str(source), "--out", str(out), "--no-ocl", "--output", "latex"],
    )

    assert result.exit_code == 0, result.output
    generated = out / "Demo.requirements.tex"
    assert generated.is_file()
    assert r"\begin{longtable}" in generated.read_text(encoding="utf-8")
    assert not (out / "Demo.requirements.pdf").exists()
