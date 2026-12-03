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
        # Use cases the model contains, plus any an actor acts on or another use case includes
        # (insertion-ordered, de-duplicated).
        use_cases = dict.fromkeys(model.contains)
        for actor in actors:
            use_cases.update(dict.fromkeys(actor.acts))
        for use_case in list(use_cases):
            use_cases.update(dict.fromkeys(_includes(use_case)))
        columns, walk_order = self._columns(use_cases)
        requirements = {}
        if not omit_refines:
            # Ordered like the use cases that refine them, so refinement links run in parallel.
            for use_case in walk_order:
                requirement = getattr(use_case, "refine", None)
                if requirement is not None:
                    requirements.setdefault(self._requirement_id(requirement), requirement)

        # 1. Actors: stick figures, outside the system boundary
        for actor in actors:
            label = links.label(actor, quote_text(actor.name))
            out.append(f'actor "{label}" as {self._actor_id(actor)}')
        out.append("")

        # 2. System boundary with the use cases as ellipses
        out.append(f'rectangle "{quote_text(model_name)}" as uc_model_{sanitize(model_name)} #F4F6F7 {{')
        for use_case in use_cases:
            label = links.label(use_case, quote_text(use_case.name))
            if use_case.description.strip():
                wrapped = textwrap.wrap(use_case.description, self.WRAP)
                if use_case.description.strip():
                    wrapped = textwrap.wrap(
                        use_case.description,
                        self.WRAP
                    )

                    label += "\\n" + "\\n".join(
                        escape(quote_text(line))
                        for line in wrapped
                    )
                performers = [a.name for a in actors if use_case in a.acts]

                style = "#D6EAF8"
                tag = ""

                included_by = [u for u in use_cases if use_case in _includes(u)]
                if not performers and not included_by:
                    style = "#FADBD8"
                elif getattr(use_case, "refine", None) is None:
                    style = "#FCF3CF"
            out.append(f'  usecase "{label}" as {self._use_case_id(use_case)} {style}{tag}')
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
            for included in _includes(use_case):
                out.append(
                    f"{self._use_case_id(use_case)} ..> "
                    f"{self._use_case_id(included)} : <<include>>"
                )
        if not omit_refines:
            for use_case in use_cases:
                requirement = getattr(use_case, "refine", None)
                if requirement is not None:
                    out.append(
                        f"{self._use_case_id(use_case)} ..> "
                        f"{self._requirement_id(requirement)} : refines"
                    )

        # 5. Layout hints (invisible): one column per include depth, each stacked in model
        #    order, and the requirements in a column of their own right of the deepest one.
        #    With left-to-right direction, "right" stacks within a column.
        ids = [[self._use_case_id(u) for u in column] for column in columns]
        if requirements:
            ids.append(list(requirements))
        for column in ids:
            for upper, lower in zip(column, column[1:]):
                out.append(f"{upper} -[hidden]right- {lower}")
        if requirements and len(columns) > 1:
            deepest = self._use_case_id(columns[-1][0])
            for requirement_id in requirements:
                out.append(f"{deepest} -[hidden]-> {requirement_id}")

        out.append("@enduml")
        return "\n".join(out)

    @staticmethod
    def _columns(use_cases) -> tuple[list[list], list]:
        """Group use cases by include depth: roots first, then what they include, and so on.

        Walking the roots in model order and each use case's includes in their declared
        order keeps an included use case level with the one that includes it. Also returns
        the use cases in walk order (each followed by what it includes).
        """
        included = {i for u in use_cases for i in _includes(u)}
        roots = [u for u in use_cases if u not in included] or list(use_cases)
        columns: list[list] = []
        placed = set()
        walk_order: list = []

        def visit(use_case, depth: int) -> None:
            if use_case in placed:  # shared or cyclic include: keep its first position
                return
            placed.add(use_case)
            walk_order.append(use_case)
            if depth == len(columns):
                columns.append([])
            columns[depth].append(use_case)
            for child in _includes(use_case):
                visit(child, depth + 1)

        for root in roots:
            visit(root, 0)
        for use_case in use_cases:  # only reachable through an include cycle
            visit(use_case, 0)
        return columns, walk_order


def _includes(use_case) -> list:
    return list(getattr(use_case, "include", None) or [])
