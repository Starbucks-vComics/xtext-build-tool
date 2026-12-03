"""PlantUML use-case diagram for a ``UCModel`` (port of ``UseCasePlantUMLConverter``)."""
from __future__ import annotations

import textwrap

from textx import get_model

from ...plantuml.common import Links, escape, header, quote_text, sanitize
from ...plantuml.presentation import PumlRenderer

_REQUIREMENT_STATUS_COLORS = {
    "APPROVED": "#D4EFDF",
    "REVIEW": "#FCF3CF",
    "DRAFT": "#D6EAF8",
    "REJECTED": "#FADBD8",
}


class UseCasesPumlRenderer(PumlRenderer):
    WRAP = 30

    @staticmethod
    def _actor_id(actor) -> str:
        return "actor_" + sanitize(actor.name)

    @staticmethod
    def _use_case_id(use_case) -> str:
        return "uc_" + sanitize(use_case.name)

    @staticmethod
    def _requirement_id(requirement) -> str:
        req_model = get_model(requirement)
        return f"req_{sanitize(req_model.name)}_{sanitize(requirement.name)}"

    def render(self, model, links: Links | None = None, layout: str = "dot", omit_refines: bool = False) -> str:
        links = links or Links()
        out = header(layout)
        model_name = model.name or "UCModel"

        actors = list(model.actor)
        # Include referenced use cases so every relationship has a rendered target.
        use_cases = dict.fromkeys(model.contains)
        for actor in actors:
            use_cases.update(dict.fromkeys(actor.acts))
        pending = list(use_cases)
        while pending:
            use_case = pending.pop()
            for included in getattr(use_case, "includes", ()):
                if included not in use_cases:
                    use_cases[included] = None
                    pending.append(included)

        boundaries = {}
        for use_case in use_cases:
            boundary = getattr(use_case, "boundary", None) or model_name
            boundaries.setdefault(boundary, []).append(use_case)

        requirements = {}
        if not omit_refines:
            for use_case in use_cases:
                requirement = getattr(use_case, "refine", None)
                if requirement is not None:
                    requirements.setdefault(self._requirement_id(requirement), requirement)

        # 1. Actors: stick figures, outside the system boundary
        for actor in actors:
            label = links.label(actor, quote_text(actor.name))
            out.append(f'actor "{label}" as {self._actor_id(actor)}')
        out.append("")

        # 2. Controller boundaries contain their use cases.
        included_use_cases = {
            included
            for use_case in use_cases
            for included in getattr(use_case, "includes", ())
        }
        for boundary, cases in boundaries.items():
            out.append(f'rectangle "{quote_text(boundary)}" as uc_boundary_{sanitize(boundary)} #F4F6F7 {{')
            for use_case in cases:
                label = links.label(use_case, quote_text(use_case.name))
                description = getattr(use_case, "description", "") or ""
                if description.strip():
                    wrapped = textwrap.wrap(description, self.WRAP)
                    label += "\\n" + "\\n".join(
                        escape(quote_text(line)) for line in wrapped
                    )
                performers = [actor for actor in actors if use_case in actor.acts]
                style = "#D6EAF8"
                if not performers and use_case not in included_use_cases:
                    style = "#FADBD8"
                elif getattr(use_case, "refine", None) is None:
                    style = "#FCF3CF"
                out.append(f'  usecase "{label}" as {self._use_case_id(use_case)} {style}')
            out.append("}")
        out.append("")

        # 3. Refined requirements are shown outside the use-case system boundary.
        if not omit_refines:
            for requirement_id, requirement in requirements.items():
                req_model = get_model(requirement)
                name = f"{req_model.name}.{requirement.name}"
                label = links.label(requirement, quote_text(name))
                details = [d for d in (requirement.status, requirement.priority) if d]
                if details:
                    label += "\\n--\\n" + " | ".join(details)
                color = _REQUIREMENT_STATUS_COLORS.get(requirement.status or "", "#EAECEE")
                out.append(f'rectangle "{label}" as {requirement_id} {color}')
            out.append("")

        # 4. Associations and refinement links.
        for actor in actors:
            for use_case in actor.acts:
                out.append(f"{self._actor_id(actor)} --> {self._use_case_id(use_case)}")
        for use_case in use_cases:
            for included in getattr(use_case, "includes", ()):
                out.append(
                    f"{self._use_case_id(use_case)} ..> {self._use_case_id(included)} : <<include>>"
                )
        if not omit_refines:
            for use_case in use_cases:
                requirement = getattr(use_case, "refine", None)
                if requirement is not None:
                    out.append(
                        f"{self._use_case_id(use_case)} ..> "
                        f"{self._requirement_id(requirement)} : refines"
                    )

        out.append("@enduml")
        return "\n".join(out)
