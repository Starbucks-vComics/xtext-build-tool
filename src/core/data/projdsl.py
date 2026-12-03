"""Requirements DSL extension: defaults, validation, and PDF/LaTeX rendering."""
from __future__ import annotations

import re

from textx import get_location
from textx.exceptions import TextXSemanticError
from ..documents import RequirementsPDFRenderer, RequirementsSpecificationPDFRenderer
from ..dsl.spec import DSLSpec
from ..latex import RequirementsLatexRenderer

REQUIREMENT_DEFAULTS = {
    "status": "DRAFT",
    "priority": "LOW",
    "verificationMethod": "ANALYSIS",
    "type": "FUNCTIONALITY",
}
_STABLE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*\Z")


def apply_requirement_defaults(requirement) -> None:
    for attr, default in REQUIREMENT_DEFAULTS.items():
        if not getattr(requirement, attr):
            setattr(requirement, attr, default)
    if requirement.verificationMethod == "ANALISYS":
        requirement.verificationMethod = "ANALYSIS"
    if requirement.type == "SUPORTABILITY":
        requirement.type = "SUPPORTABILITY"


def prepare_requirement(requirement) -> None:
    apply_requirement_defaults(requirement)
    prefixes = []
    for flag, field, keyword in (
        ("hasFeature", "feature", "WHERE"),
        ("hasState", "state", "WHILE"),
        ("hasEvent", "event", "WHEN"),
        ("hasCondition", "condition", "IF"),
    ):
        if getattr(requirement, flag):
            value = getattr(requirement, field)
            if not value.strip():
                raise TextXSemanticError(f"{keyword} clause must not be empty.", **get_location(requirement))
            prefixes.append(f"{keyword} {value}" + (" THEN" if keyword == "IF" else ","))
    if not requirement.description.strip():
        raise TextXSemanticError("EARS response must not be empty.", **get_location(requirement))
    requirement.description = " ".join(
        [*prefixes, f"THE SYSTEM SHALL {requirement.description}"]
    )


def _check_unique_names(container, children, kind: str) -> None:
    seen = set()
    for child in children:
        if child.name in seen:
            raise TextXSemanticError(
                f'Duplicate {kind} name "{child.name}" in '
                f'{type(container).__name__} "{container.name}".',
                **get_location(child),
            )
        seen.add(child.name)


def _check_stable_ids(children, kind: str) -> None:
    for child in children:
        if not _STABLE_ID.fullmatch(child.name):
            raise TextXSemanticError(
                f'{kind} identifier "{child.name}" must start with a letter and contain only '
                "letters, digits, underscores, or hyphens.",
                **get_location(child),
            )


def _check_refinement_cycles(requirements) -> None:
    visiting: set[int] = set()
    visited: set[int] = set()

    def visit(requirement) -> None:
        key = id(requirement)
        if key in visiting:
            raise TextXSemanticError(
                f'Refinement cycle includes requirement "{requirement.name}".',
                **get_location(requirement),
            )
        if key in visited:
            return
        visiting.add(key)
        for child in requirement.requirement:
            visit(child)
        visiting.remove(key)
        visited.add(key)

    for requirement in requirements:
        visit(requirement)


def check_model(model, metamodel) -> None:
    _check_unique_names(model, model.has, "Requirement")
    _check_unique_names(model, model.risks, "Risk")
    _check_stable_ids(model.has, "Requirement")
    _check_stable_ids(model.risks, "Risk")
    _check_refinement_cycles(model.has)


def configure(metamodel) -> None:
    metamodel.register_obj_processors({"Requirement": prepare_requirement})
    metamodel.register_model_processor(check_model)

SPEC = DSLSpec(
    name="projdsl",
    pattern="*.requirements",
    grammar="requirements.tx",
    root_type="ReqModel",
    description="Requirements DSL (ReqModel / Requirement / Hazard).",
    configure=configure,
    renderer=None,
    output_renderers={
        "pdf": RequirementsPDFRenderer(),
        "srs": RequirementsSpecificationPDFRenderer(),
        "latex": RequirementsLatexRenderer(),
    },
    default_outputs=("pdf", "srs"),
    ocl="requirements.ocl",
)
