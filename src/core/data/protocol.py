"""MQTT topology and BLE GATT contracts with validated JSON payloads."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, PageBreak, SimpleDocTemplate, TableStyle
from reportlab.platypus.doctemplate import LayoutError
from textx import get_location
from textx.exceptions import TextXSemanticError

from ..documents import DocumentBuildError, _draw_page, _paragraph, _styles
from ..dsl.rendering import RenderRequest
from ..dsl.spec import DSLSpec
from ..latex import _longtable, latex_code, latex_escape

_UUID = re.compile(r"(?:[0-9a-fA-F]{4}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-"
                   r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\Z")
_PLACEHOLDER = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")


def _error(obj, message: str) -> None:
    raise TextXSemanticError(message, **get_location(obj))


def _unique(items, label: str, attribute: str = "name") -> None:
    seen = set()
    for item in items:
        value = getattr(item, attribute).casefold() if attribute == "uuid" else getattr(item, attribute)
        if value in seen:
            _error(item, f"Duplicate {label}: {value}.")
        seen.add(value)


def _matches(value, kind: str) -> bool:
    if kind == "integer":
        return type(value) is int
    if kind == "number":
        return type(value) is int or type(value) is float and math.isfinite(value)
    return type(value) is {"string": str, "boolean": bool}[kind]


def payload_schema(payload) -> dict:
    properties = {}
    for field in payload.fields:
        definition = {"type": field.type, "description": field.description}
        if field.values:
            definition["enum"] = list(field.values)
        properties[field.name] = definition
    return {
        "type": "object", "additionalProperties": False,
        "properties": properties,
        "required": [field.name for field in payload.fields if field.presence == "required"],
    }


def _check_payload(payload) -> None:
    _unique(payload.fields, "payload field")
    for field in payload.fields:
        if field.values and field.type != "string":
            _error(field, "Enumerated values are supported only for string fields.")
        if len(set(field.values)) != len(field.values):
            _error(field, "Duplicate enumerated payload value.")
    try:
        example = json.loads(payload.example)
    except ValueError as exc:
        _error(payload, f"Invalid JSON payload example: {exc}")
    if not isinstance(example, dict):
        _error(payload, "Payload example must be a JSON object.")
    fields = {field.name: field for field in payload.fields}
    unknown = example.keys() - fields.keys()
    if unknown:
        _error(payload, "Unknown example field(s): " + ", ".join(sorted(unknown)))
    for field in payload.fields:
        if field.name not in example:
            if field.presence == "required":
                _error(payload, f"Missing required example field: {field.name}.")
            continue
        value = example[field.name]
        if not _matches(value, field.type):
            _error(payload, f"Example field {field.name} must be {field.type}.")
        if field.values and value not in field.values:
            _error(payload, f"Example field {field.name} is not an allowed value.")


def check_model(model, metamodel) -> None:
    if not model.topics and not model.services:
        _error(model, "Define at least one MQTT topic or BLE service.")
    for items, label in (
        (model.participants, "participant"), (model.brokers, "broker"),
        (model.routes, "route"), (model.topics, "topic"), (model.services, "BLE service"),
    ):
        _unique(items, label)
    _unique(model.topics, "topic path", "path")
    _unique(model.services, "BLE service UUID", "uuid")
    for route in model.routes:
        if (route.kind == "bridge") != bool(route.bridgeTo):
            _error(route, "Only bridge routes must specify bridgeTo.")
        if route.bridgeTo is route.broker:
            _error(route, "A bridge must connect different brokers.")
    for topic in model.topics:
        if topic.qos not in (0, 1, 2):
            _error(topic, "MQTT QoS must be 0, 1, or 2.")
        path = topic.path
        if (
            not path or any(c in "+#\0" for c in path)
            or any(c.isspace() or ord(c) < 32 for c in path)
            or len(path.encode("utf-8")) > 65535
            or any(c in "{}" for c in _PLACEHOLDER.sub("", path))
        ):
            _error(topic, "Invalid MQTT publish topic or {identifier} placeholder.")
        _unique(topic.subscribers, "subscriber")
        _unique(topic.routes, "topic route")
        if not any(route.source is topic.publisher and route.kind != "bridge" for route in topic.routes):
            _error(topic, "Topic needs a primary or fallback route from its publisher.")
        if any(route.kind != "bridge" and route.source is not topic.publisher for route in topic.routes):
            _error(topic, "Topic delivery routes must originate at its publisher.")
        _check_payload(topic.payload)
    for service in model.services:
        if not _UUID.fullmatch(service.uuid):
            _error(service, "BLE service UUID must be a 16-bit or 128-bit UUID.")
        if service.central is service.peripheral:
            _error(service, "BLE central and peripheral must differ.")
        _unique(service.messages, "BLE message")
        _unique(service.messages, "BLE characteristic UUID", "uuid")
        for message in service.messages:
            if not _UUID.fullmatch(message.uuid):
                _error(message, "BLE characteristic UUID must be a 16-bit or 128-bit UUID.")
            _check_payload(message.payload)


def configure(metamodel) -> None:
    metamodel.register_model_processor(check_model)


def contract(model) -> dict:
    def payload(value):
        return {"encoding": "json", "schema": payload_schema(value), "example": json.loads(value.example)}

    return {
        "name": model.name,
        "participants": [{"name": p.name, "description": p.description} for p in model.participants],
        "mqtt": {
            "brokers": [{"name": b.name, "description": b.description} for b in model.brokers],
            "routes": [{
                "name": r.name, "kind": r.kind, "source": r.source.name, "broker": r.broker.name,
                "via": r.via, "bridgeTo": r.bridgeTo.name if r.bridgeTo else None,
                "description": r.description,
            } for r in model.routes],
            "topics": [{
                "name": t.name, "path": t.path, "publisher": t.publisher.name,
                "subscribers": [p.name for p in t.subscribers], "routes": [r.name for r in t.routes],
                "qos": t.qos, "retain": t.retain == "true", "description": t.description,
                "payload": payload(t.payload),
            } for t in model.topics],
        },
        "ble": [{
            "name": s.name, "uuid": s.uuid, "central": s.central.name,
            "peripheral": s.peripheral.name, "description": s.description,
            "messages": [{
                "name": m.name, "uuid": m.uuid, "operation": m.operation,
                "sender": s.central.name if m.operation.startswith("write") else s.peripheral.name,
                "receiver": s.peripheral.name if m.operation.startswith("write") else s.central.name,
                "description": m.description, "payload": payload(m.payload),
            } for m in s.messages],
        } for s in model.services],
    }


def _markdown(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace(
        "|", "&#124;"
    ).replace("`", "&#96;").replace("\n", "<br>").replace("\r", "")


def _route_connection(route: dict) -> str:
    if route["kind"] == "bridge":
        text = f"{route['broker']} and {route['bridgeTo']} (managed by {route['source']})"
    else:
        text = f"{route['source']} to {route['broker']}"
    if route["via"]:
        text += f" via {route['via']}"
    return text


def _route_summary(route: dict) -> str:
    return f"{route['kind']}: {_route_connection(route)}"


class ProtocolDocumentRenderer:
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        data = contract(model)
        lines = [f"# {_markdown(model.name)}", "", "## Participants", ""]
        lines.extend(f"- **{p['name']}**: {_markdown(p['description'])}" for p in data["participants"])
        lines.extend(("", "## MQTT brokers and routes", ""))
        lines.extend(f"- **{b['name']}**: {_markdown(b['description'])}" for b in data["mqtt"]["brokers"])
        for route in data["mqtt"]["routes"]:
            lines.append(
                f"- **{route['name']}**: {_markdown(_route_summary(route))}"
                + (f". {_markdown(route['description'])}" if route["description"] else "")
            )
        for topic in data["mqtt"]["topics"]:
            lines.extend((
                "", f"## MQTT: {topic['name']}", "", f"Topic: {_markdown(topic['path'])}",
                f"Publisher: {topic['publisher']}; subscribers: {', '.join(topic['subscribers'])}",
                f"Routes: {', '.join(topic['routes'])}; QoS: {topic['qos']}; retain: {str(topic['retain']).lower()}",
                "", _markdown(topic["description"]),
            ))
            self._payload(lines, topic["payload"])
        for service in data["ble"]:
            lines.extend((
                "", f"## BLE: {service['name']}", "", f"Service UUID: {service['uuid']}",
                f"Central: {service['central']}; peripheral: {service['peripheral']}",
                "", _markdown(service["description"]),
            ))
            for message in service["messages"]:
                lines.extend((
                    "", f"### {message['name']}", "",
                    f"Characteristic UUID: {message['uuid']}; operation: {message['operation']}",
                    f"Direction: {message['sender']} -> {message['receiver']}",
                    "", _markdown(message["description"]),
                ))
                self._payload(lines, message["payload"])
        destination = Path(f"{request.target_base}.md")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return (destination,)

    @staticmethod
    def _payload(lines: list[str], payload: dict) -> None:
        lines.extend((
            "", "Encoding: JSON (UTF-8)", "",
            "| Field | Type | Required | Values | Description |",
            "| --- | --- | --- | --- | --- |",
        ))
        schema = payload["schema"]
        for name, field in schema["properties"].items():
            cells = [
                name, field["type"], "yes" if name in schema["required"] else "no",
                ", ".join(field.get("enum", [])), field["description"],
            ]
            lines.append("| " + " | ".join(_markdown(cell) for cell in cells) + " |")
        lines.extend(("", "Example:", "", "```json", json.dumps(payload["example"], indent=2), "```"))


class ProtocolJsonRenderer:
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        destination = Path(f"{request.target_base}.json")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(contract(model), indent=2, allow_nan=False) + "\n", encoding="utf-8")
        return (destination,)


class ProtocolLatexRenderer:
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        data = contract(model)
        lines = ["% Generated by ramde. Do not edit.", ""]

        def paragraph(label, value):
            lines.append(r"\noindent\textbf{" + latex_escape(label) + ":} " + value + r"\par")

        def payload(value, caption, label):
            schema = value["schema"]
            rows = []
            for name, field in schema["properties"].items():
                details = latex_escape(field["description"])
                if field.get("enum"):
                    details += r"\newline \textbf{Values:} " + ", ".join(
                        latex_code(item) for item in field["enum"]
                    )
                rows.append([
                    latex_code(name),
                    latex_escape(field["type"]) + r"\newline "
                    + ("Required" if name in schema["required"] else "Optional"),
                    details,
                ])
            lines.append(_longtable(
                model, "protocol", caption, label,
                [("Field", 0.23), ("Type", 0.15), ("Description", 0.52)],
                rows, "No payload fields defined.",
            ))
            lines.extend([r"\Needspace{5\baselineskip}", r"\noindent\textbf{Example (JSON):}",
                          r"\begin{quote}\small"])
            for line in json.dumps(value["example"], indent=2, ensure_ascii=True).splitlines():
                indent = r"\hspace*{1em}" if line.startswith("  ") else ""
                lines.append(r"\noindent " + indent + latex_code(line.lstrip()) + r"\par")
            lines.extend([r"\end{quote}", ""])

        lines.extend([r"\Needspace{8\baselineskip}", r"\subsection{Participants}"])
        lines.append(_longtable(
            model, "protocol", "Protocol participants",
            f"tab:protocol:{model.name}:participants",
            [("Participant", 0.22), ("Role", 0.70)],
            [[latex_escape(p["name"]), latex_escape(p["description"])] for p in data["participants"]],
            "No participants defined.",
        ))

        if data["mqtt"]["topics"]:
            lines.extend([r"\Needspace{8\baselineskip}", r"\subsection{MQTT Brokers and Routes}"])
            lines.append(_longtable(
                model, "protocol", "MQTT brokers", f"tab:protocol:{model.name}:brokers",
                [("Broker", 0.22), ("Role", 0.70)],
                [[latex_escape(b["name"]), latex_escape(b["description"])] for b in data["mqtt"]["brokers"]],
                "No brokers defined.",
            ))
            route_rows = []
            for route in data["mqtt"]["routes"]:
                connection = latex_escape(_route_connection(route))
                if route["description"]:
                    connection += r"\newline " + latex_escape(route["description"])
                route_rows.append([
                    latex_escape(route["name"]), latex_escape(route["kind"].capitalize()), connection,
                ])
            lines.append(r"\Needspace{8\baselineskip}")
            lines.append(_longtable(
                model, "protocol", "MQTT routes", f"tab:protocol:{model.name}:routes",
                [("Route", 0.25), ("Type", 0.14), ("Connection", 0.51)],
                route_rows, "No routes defined.",
            ))
            lines.extend([r"\subsection{MQTT Topics}", ""])
            for topic in data["mqtt"]["topics"]:
                lines.append(r"\subsubsection{" + latex_escape(topic["name"]) + "}")
                paragraph("Topic", latex_code(topic["path"]))
                paragraph("Publisher", latex_escape(topic["publisher"]))
                paragraph("Subscribers", latex_escape(", ".join(topic["subscribers"])))
                paragraph("Routes", latex_escape(", ".join(topic["routes"])))
                paragraph("QoS", str(topic["qos"]) + r"; \textbf{Retain:} " + str(topic["retain"]).lower())
                lines.extend(["", latex_escape(topic["description"]), ""])
                payload(topic["payload"], f"Payload for MQTT topic {topic['name']}",
                        f"tab:protocol:{model.name}:mqtt:{topic['name']}")

        for service in data["ble"]:
            lines.append(r"\subsection{BLE Service: " + latex_escape(service["name"]) + "}")
            paragraph("Service UUID", latex_code(service["uuid"]))
            paragraph("Central", latex_escape(service["central"]))
            paragraph("Peripheral", latex_escape(service["peripheral"]))
            lines.extend(["", latex_escape(service["description"]), ""])
            for message in service["messages"]:
                lines.append(r"\subsubsection{" + latex_escape(message["name"]) + "}")
                paragraph("Characteristic UUID", latex_code(message["uuid"]))
                paragraph("Operation", latex_escape(message["operation"]))
                paragraph("Direction", latex_escape(message["sender"] + " to " + message["receiver"]))
                lines.extend(["", latex_escape(message["description"]), ""])
                payload(message["payload"], f"Payload for BLE message {message['name']}",
                        f"tab:protocol:{model.name}:ble:{service['name']}:{message['name']}")

        destination = Path(f"{request.target_base}.tex")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return (destination,)


class ProtocolPDFRenderer:
    def render(self, model: object, request: RenderRequest) -> tuple[Path, ...]:
        data = contract(model)
        styles = _styles()
        destination = Path(f"{request.target_base}.pdf")
        destination.parent.mkdir(parents=True, exist_ok=True)
        doc = SimpleDocTemplate(
            str(destination), pagesize=landscape(A4),
            leftMargin=13 * mm, rightMargin=13 * mm,
            topMargin=16 * mm, bottomMargin=18 * mm,
            title=f"{model.name} - MQTT and BLE contract",
            author="RAMDE", subject="Textual MQTT topic and BLE message specification",
        )
        story = []

        def heading(text: str) -> None:
            story.append(_paragraph(text, styles["RAMDEHeading"]))

        def body(text: str) -> None:
            story.append(_paragraph(text, styles["RAMDEBody"]))

        story.append(_paragraph(model.name, styles["RAMDETitle"]))
        body("MQTT topic and BLE message contract")
        body(f"Source: {request.source.name}")
        heading("Participants")
        for participant in data["participants"]:
            body(f"{participant['name']}: {participant['description']}")
        if data["mqtt"]["brokers"]:
            heading("MQTT brokers and routes")
            for broker in data["mqtt"]["brokers"]:
                body(f"{broker['name']}: {broker['description']}")
            for route in data["mqtt"]["routes"]:
                body(f"{route['name']}: {_route_summary(route)}")
                if route["description"]:
                    body(route["description"])
        for topic in data["mqtt"]["topics"]:
            story.append(PageBreak())
            heading(f"MQTT topic: {topic['name']}")
            body(f"Topic: {topic['path']}")
            body(f"Publisher: {topic['publisher']}; subscribers: {', '.join(topic['subscribers'])}")
            body(f"Routes: {', '.join(topic['routes'])}")
            body(f"QoS: {topic['qos']}; retain: {str(topic['retain']).lower()}")
            body(topic["description"])
            self._payload(story, topic["payload"], styles, doc.width)
        for service in data["ble"]:
            story.append(PageBreak())
            heading(f"BLE service: {service['name']}")
            body(f"Service UUID: {service['uuid']}")
            body(f"Central: {service['central']}; peripheral: {service['peripheral']}")
            body(service["description"])
            for message in service["messages"]:
                heading(f"BLE message: {message['name']}")
                body(f"Characteristic UUID: {message['uuid']}")
                body(f"Operation: {message['operation']}")
                body(f"Direction: {message['sender']} -> {message['receiver']}")
                body(message["description"])
                self._payload(story, message["payload"], styles, doc.width)

        def draw_page(canvas, document) -> None:
            _draw_page(canvas, document, model.name)

        try:
            doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
        except LayoutError as exc:
            raise DocumentBuildError(f"Protocol PDF layout failed for {destination}: {exc}") from exc
        return (destination,)

    @staticmethod
    def _payload(story: list, payload: dict, styles, width: float) -> None:
        story.append(_paragraph("Payload: JSON (UTF-8)", styles["RAMDEBodyBold"]))
        headers = ["Field", "Type", "Required", "Values", "Description"]
        rows = [[_paragraph(text, styles["RAMDEHeader"]) for text in headers]]
        schema = payload["schema"]
        for name, field in schema["properties"].items():
            cells = [
                name, field["type"], "yes" if name in schema["required"] else "no",
                ", ".join(field.get("enum", [])) or "--", field["description"],
            ]
            rows.append([_paragraph(text, styles["RAMDEBody"]) for text in cells])
        table = LongTable(
            rows, colWidths=[width * fraction for fraction in (0.16, 0.09, 0.08, 0.23, 0.44)],
            repeatRows=1, hAlign="LEFT",
        )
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
        story.append(table)
        story.append(_paragraph("Example (JSON):", styles["RAMDEBodyBold"]))
        story.append(_paragraph(json.dumps(payload["example"], indent=2), styles["RAMDEBody"]))


SPEC = DSLSpec(
    name="protocol",
    pattern="*.protocol",
    grammar="protocol.tx",
    root_type="ProtocolModel",
    description="MQTT topics, broker routes and BLE GATT message contracts.",
    configure=configure,
    renderer=None,
    output_renderers={
        "pdf": ProtocolPDFRenderer(),
        "protocol": ProtocolDocumentRenderer(),
        "json": ProtocolJsonRenderer(),
        "latex": ProtocolLatexRenderer(),
    },
    default_outputs=("pdf", "protocol", "json"),
)
