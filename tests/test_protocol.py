from __future__ import annotations

import json
import shutil
import subprocess

import pytest
from click.testing import CliRunner

from core.cli import main


MODEL = r'''Protocol Test {
    participants {
        participant Main description "Central",
        participant Module description "Peripheral",
        participant Server description "Monitor"
    }
    mqtt {
        brokers {
            broker Local description "Mosquitto",
            broker Cloud description "EMQX"
        }
        routes {
            route primary primary from Module to Local via "Funnel" description "Primary",
            route fallback fallback from Module to Cloud description "Fallback",
            route bridge bridge from Server to Local bridgeTo Cloud description "Bridge"
        }
        topics {
            topic status "devices/{deviceId}/status" {
                publisher Module subscribers (Server) routes (primary, fallback, bridge)
                qos 1 retain true description "Telemetry"
                payload json {
                    field stock integer required description "Capsules",
                    field state string optional values ("idle", "fault") description "State"
                } example "{\"stock\":12,\"state\":\"idle\"}"
            }
        }
    }
    ble {
        service Control "a5e10000-2dc5-4e77-8f08-6b6b9d915001" {
            central Main peripheral Module description "Service"
            messages {
                message dispense "a5e10001-2dc5-4e77-8f08-6b6b9d915001" write {
                    description "Command"
                    payload json {
                        field requestId string required description "Correlation"
                    } example "{\"requestId\":\"r1\"}"
                },
                message status "a5e10002-2dc5-4e77-8f08-6b6b9d915001" indicate {
                    description "Result"
                    payload json {
                        field detected boolean required description "IR"
                    } example "{\"detected\":true}"
                }
            }
        }
    }
}'''


def _build(tmp_path, text, *options):
    source = tmp_path / "Test.protocol"
    source.write_text(text, encoding="utf-8")
    output = tmp_path / "out"
    result = CliRunner().invoke(main, [
        "build", str(source), "--out", str(output), "--no-ocl", "--no-svg", *options,
    ])
    return result, output


def test_protocol_build_outputs_and_directions(tmp_path):
    result, output = _build(tmp_path, MODEL)
    assert result.exit_code == 0, result.output
    data = json.loads((output / "Test.protocol.json").read_text(encoding="utf-8"))
    assert "description" not in data
    topic = data["mqtt"]["topics"][0]
    assert topic["retain"] is True
    assert topic["routes"] == ["primary", "fallback", "bridge"]
    assert topic["payload"]["schema"] == {
        "type": "object", "additionalProperties": False,
        "required": ["stock"],
        "properties": {
            "stock": {"type": "integer", "description": "Capsules"},
            "state": {"type": "string", "description": "State", "enum": ["idle", "fault"]},
        },
    }
    assert topic["payload"]["example"] == {"stock": 12, "state": "idle"}
    command, status = data["ble"][0]["messages"]
    assert (command["sender"], command["receiver"]) == ("Main", "Module")
    assert (status["sender"], status["receiver"]) == ("Module", "Main")
    assert (output / "Test.protocol.pdf").read_bytes().startswith(b"%PDF-")
    assert {path.suffix for path in output.iterdir()} == {".pdf", ".md", ".json"}
    document = (output / "Test.protocol.md").read_text(encoding="utf-8")
    assert "| stock | integer | yes |" in document
    assert "Characteristic UUID: a5e10001" in document
    assert "Direction: Module -> Main" in document
    assert "retain: true" in document


def test_default_outputs_do_not_need_plantuml(tmp_path, monkeypatch):
    from core.plantuml import render

    monkeypatch.setattr(render, "find_plantuml_jar", lambda: pytest.fail("No diagram requested"))
    result, output = _build(tmp_path, MODEL)
    assert result.exit_code == 0, result.output
    assert {path.suffix for path in output.iterdir()} == {".pdf", ".md", ".json"}


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="PDF text extraction needs pdftotext")
def test_pdf_contains_textual_contract(tmp_path):
    result, output = _build(
        tmp_path, MODEL.replace('description "Telemetry"', 'description "Telemetry <reading> & status"'),
        "--output", "pdf",
    )
    assert result.exit_code == 0, result.output
    assert list(output.iterdir()) == [output / "Test.protocol.pdf"]
    text = subprocess.check_output(
        ["pdftotext", "-layout", str(output / "Test.protocol.pdf"), "-"], text=True,
    )
    for expected in (
        "MQTT topic: status", "devices/{deviceId}/status", "QoS: 1; retain: true",
        "Telemetry <reading> & status", "stock", "integer", "Capsules",
        "BLE service: Control", "a5e10000-2dc5-4e77-8f08-6b6b9d915001",
        "BLE message: dispense", "Operation: write", "Direction: Main -> Module",
        "BLE message: status", "Operation: indicate", "Direction: Module -> Main",
        "Example (JSON)", '"requestId": "r1"', "Page 1",
    ):
        assert expected in text


def test_protocol_does_not_offer_uml(tmp_path):
    result, output = _build(tmp_path, MODEL, "--output", "diagram")
    assert result.exit_code != 0
    assert "None of the selected output formats are supported" in result.output
    assert not output.exists()


def test_protocol_latex_contains_contract_and_escapes_text(tmp_path):
    text = MODEL.replace('description "Telemetry"', 'description "A & B: 100%_safe"')
    text = text.replace('description "Central"', 'description "Main & central"')
    text = text.replace(r'\"requestId\":\"r1\"', r'\"requestId\":\"r_1&#%\"')
    result, output = _build(tmp_path, text, "--output", "latex")
    assert result.exit_code == 0, result.output
    assert {path.name for path in output.iterdir()} == {"Test.protocol.tex"}
    fragment = (output / "Test.protocol.tex").read_text(encoding="utf-8")
    for expected in (
        r"A \& B: 100\%\_safe",
        r"\subsection{MQTT Brokers and Routes}",
        r"\subsection{MQTT Topics}",
        r"\subsection{BLE Service: Control}",
        r"\caption{Protocol participants}",
        r"\caption{MQTT brokers}",
        r"\caption{MQTT routes}",
        r"Main & Main \& central \\",
        r"\textbf{Direction:} Main to Module",
        r"\textbf{Direction:} Module to Main",
        r"\caption{Payload for MQTT topic status}",
        r"\caption{Payload for BLE message dispense}",
        r"\textbf{Values:}",
        r"r\_\allowbreak{}1\&\#\%",
        r"\begin{longtable}",
    ):
        assert expected in fragment


def test_protocol_rejects_top_level_description(tmp_path):
    result, output = _build(tmp_path, MODEL.replace("Protocol Test {", 'Protocol Test { description "Old"'))
    assert result.exit_code != 0
    assert not output.exists()


def test_route_description_is_optional_and_bridge_is_clear(tmp_path):
    text = MODEL.replace(' via "Funnel" description "Primary"', ' via "Funnel"')
    result, output = _build(tmp_path, text, "--output", "latex", "--output", "protocol", "--output", "json")
    assert result.exit_code == 0, result.output
    data = json.loads((output / "Test.protocol.json").read_text(encoding="utf-8"))
    assert data["mqtt"]["routes"][0]["description"] == ""
    assert data["mqtt"]["routes"][2]["description"] == "Bridge"
    latex = (output / "Test.protocol.tex").read_text(encoding="utf-8")
    markdown = (output / "Test.protocol.md").read_text(encoding="utf-8")
    assert r"primary & Primary & Module to Local via Funnel \\" in latex.splitlines()
    assert "- **primary**: primary: Module to Local via Funnel" in markdown.splitlines()
    assert r"bridge & Bridge & Local and Cloud (managed by Server)\newline Bridge \\" in latex
    assert "bridge: Local and Cloud (managed by Server). Bridge" in markdown


@pytest.mark.parametrize("transport", ["mqtt", "ble"])
def test_protocol_latex_single_transport(tmp_path, transport):
    prefix, rest = MODEL.split("    mqtt {", 1)
    mqtt, ble = rest.split("    ble {", 1)
    text = prefix + ("    mqtt {" + mqtt + "}" if transport == "mqtt" else "    ble {" + ble)
    result, output = _build(tmp_path, text, "--output", "latex")
    assert result.exit_code == 0, result.output
    fragment = (output / "Test.protocol.tex").read_text(encoding="utf-8")
    assert (r"\subsection{MQTT Topics}" in fragment) is (transport == "mqtt")
    assert (r"\subsection{BLE Service: Control}" in fragment) is (transport == "ble")


@pytest.mark.parametrize("old,new,error", [
    ("qos 1", "qos 3", "MQTT QoS"),
    ("devices/{deviceId}/status", "devices/+/status", "Invalid MQTT publish topic"),
    ("devices/{deviceId}/status", "devices/{bad-id}/status", "Invalid MQTT publish topic"),
    ("publisher Module", "publisher Main", "route from its publisher"),
    ("bridgeTo Cloud", "bridgeTo Local", "different brokers"),
    ("bridgeTo Cloud", "", "bridgeTo"),
    ('"a5e10001-2dc5-4e77-8f08-6b6b9d915001"', '"bad"', "characteristic UUID"),
    ("peripheral Module", "peripheral Main", "must differ"),
    (r'\"stock\":12', r'\"stock\":true', "must be integer"),
    (r'\"stock\":12', r'\"stock\":null', "must be integer"),
    (r'\"stock\":12,', "", "Missing required example field"),
    (r'\"state\":\"idle\"', r'\"state\":\"other\"', "not an allowed value"),
    (r'\"stock\":12', r'\"stock\":12,\"extra\":1', "Unknown example field"),
    ('field stock integer', 'field stock number', None),
    ('publisher Module', 'publisher Missing', 'Unknown object'),
    (r'\"stock\":12', r'\"stock\":', 'Invalid JSON payload example'),
])
def test_protocol_validation(tmp_path, old, new, error):
    result, output = _build(tmp_path, MODEL.replace(old, new), "--output", "json")
    if error is None:
        assert result.exit_code == 0, result.output
    else:
        assert result.exit_code != 0, result.output
        assert error in result.output
        assert not output.exists()


def test_duplicate_characteristic_rejected(tmp_path):
    result, _ = _build(tmp_path, MODEL.replace("a5e10002", "a5e10001"))
    assert result.exit_code != 0
    assert "Duplicate BLE characteristic UUID" in result.output


@pytest.mark.parametrize("size,valid", [(65535, True), (65536, False)])
def test_topic_utf8_byte_limit(tmp_path, size, valid):
    topic = "\u00e9" * (size // 2) + ("a" if size % 2 else "")
    result, _ = _build(
        tmp_path, MODEL.replace("devices/{deviceId}/status", topic), "--output", "json",
    )
    assert (result.exit_code == 0) is valid, result.output
    if not valid:
        assert "Invalid MQTT publish topic" in result.output


def test_nonfinite_example_number_rejected(tmp_path):
    text = MODEL.replace("stock integer", "stock number").replace(r'\"stock\":12', r'\"stock\":NaN')
    result, _ = _build(tmp_path, text)
    assert result.exit_code != 0
    assert "must be number" in result.output


@pytest.mark.parametrize("transport", ["mqtt", "ble"])
def test_single_transport_contract(tmp_path, transport):
    prefix, rest = MODEL.split("    mqtt {", 1)
    mqtt, ble = rest.split("    ble {", 1)
    text = prefix + ("    mqtt {" + mqtt + "}" if transport == "mqtt" else "    ble {" + ble)
    result, output = _build(tmp_path, text)
    assert result.exit_code == 0, result.output
    data = json.loads((output / "Test.protocol.json").read_text(encoding="utf-8"))
    assert bool(data["mqtt"]["topics"]) is (transport == "mqtt")
    assert bool(data["ble"]) is (transport == "ble")


def test_check_rejects_invalid_protocol(tmp_path):
    source = tmp_path / "Invalid.protocol"
    source.write_text(MODEL.replace("qos 1", "qos 7"), encoding="utf-8")
    result = CliRunner().invoke(main, ["check", str(source)])
    assert result.exit_code != 0
    assert "MQTT QoS" in result.output
