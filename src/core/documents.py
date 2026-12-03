"""Requirements reporting and standalone specifications for ``projdsl`` models."""
from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    LongTable,
    PageBreak,
    Paragraph,
    PageTemplate,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.doctemplate import LayoutError
from reportlab.platypus.tableofcontents import TableOfContents
from textx import get_model

from .dsl.rendering import OutputRenderer, RenderRequest


class DocumentBuildError(RuntimeError):
    """Requirements models or their PDFs could not be built."""


def _requirement_key(requirement) -> str:
    owner = get_model(requirement)
    return f"{owner.name}.{requirement.name}" if owner else requirement.name


def _register_fonts() -> None:
    if "RAMDE" in pdfmetrics.getRegisteredFontNames():
        return
    font_dir = Path(reportlab.__file__).parent / "fonts"
    pdfmetrics.registerFont(TTFont("RAMDE", str(font_dir / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("RAMDE-Bold", str(font_dir / "VeraBd.ttf")))
    pdfmetrics.registerFont(TTFont("RAMDE-Italic", str(font_dir / "VeraIt.ttf")))
    pdfmetrics.registerFontFamily(
        "RAMDE", normal="RAMDE", bold="RAMDE-Bold", italic="RAMDE-Italic",
        boldItalic="RAMDE-Bold",
    )


def _styles():
    _register_fonts()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="RAMDETitle", parent=styles["Title"], fontName="RAMDE-Bold",
        fontSize=22, leading=27, alignment=TA_CENTER, spaceAfter=8 * mm,
    ))
    styles.add(ParagraphStyle(
        name="RAMDEHeading", parent=styles["Heading2"], fontName="RAMDE-Bold",
        fontSize=14, leading=18, textColor=colors.HexColor("#17365D"),
        spaceBefore=5 * mm, spaceAfter=2 * mm, keepWithNext=True,
    ))
    styles.add(ParagraphStyle(
        name="RAMDEBody", parent=styles["BodyText"], fontName="RAMDE",
        fontSize=8, leading=10,
    ))
    styles.add(ParagraphStyle(
        name="RAMDEBodyBold", parent=styles["RAMDEBody"], fontName="RAMDE-Bold",
    ))
    styles.add(ParagraphStyle(
        name="RAMDEHeader", parent=styles["RAMDEBodyBold"], textColor=colors.white,
    ))
    styles.add(ParagraphStyle(
        name="RAMDESmall", parent=styles["Normal"], fontName="RAMDE",
        fontSize=7.5, leading=9, textColor=colors.HexColor("#475569"),
    ))
    styles.add(ParagraphStyle(
        name="SRSCoverTitle", parent=styles["Title"], fontName="RAMDE-Bold",
        fontSize=25, leading=31, alignment=TA_CENTER, spaceAfter=12 * mm,
    ))
    styles.add(ParagraphStyle(
        name="SRSCoverProject", parent=styles["Heading1"], fontName="RAMDE-Bold",
        fontSize=18, leading=23, alignment=TA_CENTER, spaceAfter=8 * mm,
    ))
    styles.add(ParagraphStyle(
        name="SRSHeading1", parent=styles["Heading1"], fontName="RAMDE-Bold",
        fontSize=16, leading=20, textColor=colors.HexColor("#17365D"),
        spaceBefore=5 * mm, spaceAfter=3 * mm, keepWithNext=True,
    ))
    styles.add(ParagraphStyle(
        name="SRSHeading2", parent=styles["Heading2"], fontName="RAMDE-Bold",
        fontSize=11, leading=14, textColor=colors.HexColor("#334155"),
        spaceBefore=3 * mm, spaceAfter=2 * mm, keepWithNext=True,
    ))
    styles.add(ParagraphStyle(
        name="SRSBody", parent=styles["RAMDEBody"], fontSize=8.5, leading=11,
    ))
    styles.add(ParagraphStyle(
        name="SRSToc1", parent=styles["RAMDEBody"], fontName="RAMDE-Bold",
        fontSize=10, leading=14, spaceBefore=3,
    ))
    styles.add(ParagraphStyle(
        name="SRSToc2", parent=styles["RAMDEBody"], fontSize=9, leading=12,
        leftIndent=12 * mm,
    ))
    return styles


def _paragraph(value, style) -> Paragraph:
    safe = escape(str(value or "")).replace("\n", "<br/>")
    return Paragraph(safe, style)


def _requirement_rows(model, styles, external_trace) -> list[list[Paragraph]]:
    parents: dict[int, list[str]] = {}
    children: dict[int, list[str]] = {}
    for parent in model.has:
        for child in parent.requirement:
            parents.setdefault(id(child), []).append(parent.name)
            children.setdefault(id(parent), []).append(child.name)

    rows = [[
        _paragraph("ID", styles["RAMDEHeader"]),
        _paragraph("Requirement", styles["RAMDEHeader"]),
        _paragraph("Properties", styles["RAMDEHeader"]),
        _paragraph("Traceability", styles["RAMDEHeader"]),
    ]]
    for requirement in model.has:
        title = requirement.title or requirement.name
        description = escape(str(requirement.description or "")).replace("\n", "<br/>")
        requirement_text = f"<b>{escape(str(title))}</b>"
        if description:
            requirement_text += "<br/>" + description

        properties = [
            ("Status", requirement.status),
            ("Priority", requirement.priority),
            ("Type", requirement.type),
            ("Verification", requirement.verificationMethod),
            ("Author", requirement.author),
        ]
        property_text = "<br/>".join(
            f"<b>{escape(label)}:</b> {escape(str(value))}"
            for label, value in properties if value
        ) or "--"
        trace = []
        if parents.get(id(requirement)):
            trace.append("Refines: " + ", ".join(parents[id(requirement)]))
        if children.get(id(requirement)):
            trace.append("Refined by: " + ", ".join(children[id(requirement)]))
        if requirement.mitigates:
            trace.append("Mitigates: " + ", ".join(risk.name for risk in requirement.mitigates))
        trace.extend(external_trace.get(f"{model.name}.{requirement.name}", []))
        rows.append([
            _paragraph(requirement.name, styles["RAMDEBodyBold"]),
            Paragraph(requirement_text, styles["RAMDEBody"]),
            Paragraph(property_text, styles["RAMDEBody"]),
            _paragraph("\n".join(trace) or "--", styles["RAMDEBody"]),
        ])
    return rows


def _external_trace(related_models) -> dict[str, list[str]]:
    trace: dict[str, list[str]] = {}

    def add(requirement, source: str) -> None:
        trace.setdefault(_requirement_key(requirement), []).append(source)

    for _, related in related_models:
        if type(related).__name__ == "UCModel":
            for use_case in related.contains:
                if use_case.refine:
                    add(use_case.refine, f"Use case: {use_case.name}")
        elif type(related).__name__ == "StateMachineModel":
            for state in related.states:
                for requirement in state.satisfies:
                    add(requirement, f"State: {state.name}")
            for transition in related.transitions:
                for requirement in transition.satisfies:
                    add(requirement, f"Transition: {transition.source.name} -> {transition.target.name}")
    return trace


def _coverage_rows(model, styles, external_trace) -> list[list[Paragraph]]:
    requirements = list(model.has)
    total = len(requirements)
    rows = [[
        _paragraph("Coverage measure", styles["RAMDEHeader"]),
        _paragraph("Count", styles["RAMDEHeader"]),
        _paragraph("Coverage", styles["RAMDEHeader"]),
    ]]

    def add_group(name: str, values) -> None:
        counts = Counter(values)
        if not counts:
            counts["Unspecified"] = 0
        for label, count in sorted(counts.items()):
            percent = count / total * 100 if total else 0
            rows.append([
                _paragraph(f"{name}: {label}", styles["RAMDEBody"]),
                _paragraph(str(count), styles["RAMDEBody"]),
                _paragraph(f"{percent:.1f}%", styles["RAMDEBody"]),
            ])

    add_group("Status", (item.status or "Unspecified" for item in requirements))
    add_group("Verification", (item.verificationMethod or "Unspecified" for item in requirements))
    linked = sum(bool(external_trace.get(f"{model.name}.{item.name}")) for item in requirements)
    rows.append([
        _paragraph("Use-case/state traceability", styles["RAMDEBody"]),
        _paragraph(str(linked), styles["RAMDEBody"]),
        _paragraph(f"{linked / total * 100:.1f}%" if total else "0.0%", styles["RAMDEBody"]),
    ])
    return rows


def _coverage_table(rows, width):
    table = Table(rows, colWidths=[width * 0.62, width * 0.16, width * 0.22], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _risk_rows(model, styles) -> list[list[Paragraph]]:
    mitigators: dict[int, list[str]] = {}
    for requirement in model.has:
        for risk in requirement.mitigates:
            mitigators.setdefault(id(risk), []).append(requirement.name)
    if not model.risks:
        return []
    rows = [[
        _paragraph("Hazard", styles["RAMDEHeader"]),
        _paragraph("Description", styles["RAMDEHeader"]),
        _paragraph("Risk", styles["RAMDEHeader"]),
        _paragraph("Mitigated by", styles["RAMDEHeader"]),
    ]]
    for risk in model.risks:
        assessment = risk.risk
        risk_text = (
            f"{escape(str(assessment.description))}<br/>"
            f"<b>Likelihood:</b> {escape(str(assessment.likelihood))}<br/>"
            f"<b>Severity:</b> {escape(str(assessment.severity))}"
        )
        rows.append([
            _paragraph(risk.name, styles["RAMDEBodyBold"]),
            _paragraph(risk.description or "--", styles["RAMDEBody"]),
            Paragraph(risk_text, styles["RAMDEBody"]),
            _paragraph(", ".join(mitigators.get(id(risk), [])) or "Unmitigated", styles["RAMDEBody"]),
        ])
    return rows


def _draw_page(canvas, doc, title: str) -> None:
    canvas.saveState()
    width, _ = landscape(A4)
    canvas.setFont("RAMDE", 7)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawString(doc.leftMargin, 10 * mm, title)
    canvas.drawRightString(width - doc.rightMargin, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _write_pdf(path: Path, source: Path, model, related_models) -> None:
    styles = _styles()
    title = model.title or model.name
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(path), pagesize=landscape(A4),
        leftMargin=13 * mm, rightMargin=13 * mm,
        topMargin=16 * mm, bottomMargin=18 * mm,
        title=title,
        author=model.author or "RAMDE",
        subject=f"Requirements specification for {model.name}",
    )
    metadata_rows = [
        [_paragraph("Model", styles["RAMDEBodyBold"]), _paragraph(model.name, styles["RAMDEBody"])],
        [_paragraph("Version", styles["RAMDEBodyBold"]), _paragraph(model.version or "Unversioned", styles["RAMDEBody"])],
        [_paragraph("Revision", styles["RAMDEBodyBold"]), _paragraph(model.revision or "Unspecified", styles["RAMDEBody"])],
        [_paragraph("Author", styles["RAMDEBodyBold"]), _paragraph(model.author or "Unspecified", styles["RAMDEBody"])],
        [_paragraph("Organization", styles["RAMDEBodyBold"]), _paragraph(model.organization or "Unspecified", styles["RAMDEBody"])],
        [_paragraph("Source", styles["RAMDEBodyBold"]), _paragraph(source.name, styles["RAMDEBody"])],
    ]
    metadata_table = Table(metadata_rows, colWidths=[doc.width * 0.18, doc.width * 0.82], hAlign="LEFT")
    metadata_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    external_trace = _external_trace(related_models)
    story = [
        Spacer(1, 15 * mm),
        _paragraph(title, styles["RAMDETitle"]),
        _paragraph(
            f"Generated {date.today().isoformat()} | {len(model.has)} requirement(s)",
            styles["RAMDESmall"],
        ),
        Spacer(1, 8 * mm),
        metadata_table,
        _paragraph("Coverage summary", styles["RAMDEHeading"]),
        _coverage_table(_coverage_rows(model, styles, external_trace), doc.width),
        _paragraph("Requirements", styles["RAMDEHeading"]),
    ]
    story.append(_paragraph(model.name, styles["RAMDEHeading"]))
    width = doc.width
    requirement_table = LongTable(
        _requirement_rows(model, styles, external_trace),
        colWidths=[width * 0.10, width * 0.43, width * 0.22, width * 0.25],
        repeatRows=1, splitByRow=1, hAlign="LEFT",
    )
    requirement_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(requirement_table)

    risks = _risk_rows(model, styles)
    if risks:
        story.append(_paragraph("Hazard register", styles["RAMDEHeading"]))
        risk_table = Table(
            risks, colWidths=[width * 0.14, width * 0.38, width * 0.30, width * 0.18],
            repeatRows=1, hAlign="LEFT",
        )
        risk_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7F1D1D")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FEF2F2")]),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(risk_table)

    try:
        doc.build(
            story,
            onFirstPage=lambda canvas, page: _draw_page(canvas, page, title),
            onLaterPages=lambda canvas, page: _draw_page(canvas, page, title),
        )
    except LayoutError as exc:
        raise DocumentBuildError(f"PDF layout failed for {path}: {exc}") from exc


def _srs_requirement_rows(model, styles) -> list[list[Paragraph]]:
    parents: dict[int, object] = {}
    for parent in model.has:
        for child in parent.requirement:
            parents.setdefault(id(child), parent)

    def depth(requirement) -> int:
        current = requirement
        seen = set()
        result = 0
        while id(current) in parents and id(current) not in seen:
            seen.add(id(current))
            current = parents[id(current)]
            result += 1
        return result

    rows = [[
        _paragraph("ID", styles["RAMDEHeader"]),
        _paragraph("Requirement", styles["RAMDEHeader"]),
        _paragraph("Mitigates", styles["RAMDEHeader"]),
        _paragraph("Verification", styles["RAMDEHeader"]),
    ]]
    for requirement in model.has:
        description = escape(str(requirement.description or "")).replace("\n", "<br/>")
        title = escape(str(requirement.title or requirement.name))
        properties = [
            f"Status: {escape(str(requirement.status or 'Unspecified'))}",
            f"Priority: {escape(str(requirement.priority or 'Unspecified'))}",
            f"Type: {escape(str(requirement.type or 'Unspecified'))}",
        ]
        body = f"<b>{title}</b>"
        if description:
            body += "<br/>" + description
        body += '<br/><font size="7" color="#475569">' + " | ".join(properties) + "</font>"
        body_style = ParagraphStyle(
            name=f"SRSRequirementDepth{depth(requirement)}",
            parent=styles["SRSBody"],
            leftIndent=depth(requirement) * 4 * mm,
        )
        risk = ", ".join(escape(item.name) for item in requirement.mitigates) or "--"
        rows.append([
            _paragraph(requirement.name, styles["RAMDEBodyBold"]),
            Paragraph(body, body_style),
            Paragraph(risk, styles["SRSBody"]),
            _paragraph(requirement.verificationMethod or "--", styles["SRSBody"]),
        ])
    return rows


def _draw_srs_page(canvas, doc) -> None:
    if doc.page <= 1:
        return
    canvas.saveState()
    canvas.setFont("RAMDE", 7)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawCentredString(A4[0] / 2, 10 * mm, str(doc.page - 1))
    canvas.restoreState()


class _SRSReportDocTemplate(BaseDocTemplate):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.width = self.pagesize[0] - self.leftMargin - self.rightMargin
        self.height = self.pagesize[1] - self.topMargin - self.bottomMargin
        frame = Frame(
            self.leftMargin, self.bottomMargin, self.width, self.height, id="normal",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        self.addPageTemplates(PageTemplate(
            id="normal", frames=frame, onPage=_draw_srs_page,
        ))

    def afterFlowable(self, flowable) -> None:
        if not isinstance(flowable, Paragraph):
            return
        text = flowable.getPlainText()
        if text == "Contents":
            return
        levels = {"SRSHeading1": 0, "SRSHeading2": 1}
        level = levels.get(flowable.style.name)
        if level is not None:
            self.notify("TOCEntry", (level, text, self.page - 1))


def _write_srs_pdf(path: Path, source: Path, model, related_models) -> None:
    styles = _styles()
    title = model.title or model.name
    project_title = title
    suffix = " requirements specification"
    if project_title.casefold().endswith(suffix):
        project_title = project_title[:-len(suffix)].rstrip()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _SRSReportDocTemplate(
        str(path), pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"Software Requirements Specification - {title}",
        author=model.author or "RAMDE",
        subject=f"Requirements specification for {model.name}",
    )
    toc = TableOfContents()
    toc.levelStyles = [styles["SRSToc1"], styles["SRSToc2"]]
    cover_rows = [
        [_paragraph("Model", styles["RAMDEBodyBold"]), _paragraph(model.name, styles["SRSBody"])],
        [_paragraph("Version", styles["RAMDEBodyBold"]), _paragraph(model.version or "Unversioned", styles["SRSBody"])],
        [_paragraph("Revision", styles["RAMDEBodyBold"]), _paragraph(model.revision or "Unspecified", styles["SRSBody"])],
        [_paragraph("Author", styles["RAMDEBodyBold"]), _paragraph(model.author or "Unspecified", styles["SRSBody"])],
        [_paragraph("Organization", styles["RAMDEBodyBold"]), _paragraph(model.organization or "Unspecified", styles["SRSBody"])],
        [_paragraph("Generated", styles["RAMDEBodyBold"]), _paragraph(date.today().isoformat(), styles["SRSBody"])],
        [_paragraph("Source", styles["RAMDEBodyBold"]), _paragraph(source.name, styles["SRSBody"])],
    ]
    cover_table = Table(cover_rows, colWidths=[35 * mm, 115 * mm], hAlign="CENTER")
    cover_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story = [
        Spacer(1, 0.22 * A4[1]),
        Paragraph("Software Requirements Specification", styles["SRSCoverTitle"]),
        Paragraph(escape(project_title), styles["SRSCoverProject"]),
        Spacer(1, 8 * mm),
        cover_table,
        PageBreak(),
        Paragraph("Contents", styles["SRSHeading1"]),
        toc,
        PageBreak(),
    ]

    section_number = 1
    story.append(Paragraph(f"{section_number} Requirements", styles["SRSHeading1"]))
    story.append(Paragraph(f"{section_number}.1 {escape(model.name)}", styles["SRSHeading2"]))
    requirement_table = LongTable(
        _srs_requirement_rows(model, styles),
        colWidths=[doc.width * 0.13, doc.width * 0.52, doc.width * 0.15, doc.width * 0.20],
        repeatRows=1, splitByRow=1, hAlign="LEFT",
    )
    requirement_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17365D")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(requirement_table)
    story.append(Paragraph(f"{section_number}.2 Coverage summary", styles["SRSHeading2"]))
    external_trace = _external_trace(related_models)
    story.append(_coverage_table(_coverage_rows(model, styles, external_trace), doc.width))

    if model.risks:
        section_number += 1
        story.append(Paragraph(f"{section_number} Hazard register", styles["SRSHeading1"]))
        risk_table = Table(
            _risk_rows(model, styles),
            colWidths=[doc.width * 0.14, doc.width * 0.38, doc.width * 0.30, doc.width * 0.18],
            repeatRows=1, hAlign="LEFT",
        )
        risk_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7F1D1D")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FEF2F2")]),
        ]))
        story.append(risk_table)

    try:
        doc.multiBuild(story)
    except LayoutError as exc:
        raise DocumentBuildError(f"SRS PDF layout failed for {path}: {exc}") from exc


class RequirementsPDFRenderer(OutputRenderer):
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        if request.related_errors:
            failures = "\n".join(f"{path}: {error}" for path, error in request.related_errors)
            raise DocumentBuildError(f"Cannot prepare requirements traceability for the PDF:\n{failures}")

        related_models = request.related_models or ((request.source, model),)

        destination = request.target_base.with_suffix(".pdf")
        _write_pdf(destination, request.source, model, related_models)
        return (destination,)


class RequirementsSpecificationPDFRenderer(OutputRenderer):
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        relevant_suffixes = {".usecase", ".state"}
        relevant_errors = [
            (path, error) for path, error in request.related_errors
            if path.suffix in relevant_suffixes
        ]
        if relevant_errors:
            failures = "\n".join(f"{path}: {error}" for path, error in relevant_errors)
            raise DocumentBuildError(f"Cannot prepare SRS requirements traceability:\n{failures}")

        related_models = request.related_models or ((request.source, model),)

        destination = request.target_base.with_suffix(".srs.pdf")
        _write_srs_pdf(destination, request.source, model, related_models)
        return (destination,)
