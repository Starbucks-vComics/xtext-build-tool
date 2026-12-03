from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from core.cli import main
from core import build
from core.plantuml import to_plantuml


def test_rest_build_renders_http_and_requirement_links(tmp_path, monkeypatch):
    from core.plantuml import render

    requirements = tmp_path / "Access.requirements"
    requirements.write_text(
        'ReqModel Access { has { Requirement LOGIN { '
        'THE SYSTEM SHALL "authenticate users"; } } }', encoding="utf-8"
    )
    source = tmp_path / "Api.rest"
    source.write_text(
        r'''RestApi AccessApi {
            baseUrl "https://example.test/v1/"
            endpoints {
                endpoint login POST "/login" {
                    description "Authenticate a user\nfor clients"
                    headers { header "Content-Type" "application/json" }
                    query { parameter "return to" "/my page?x=1" }
                    body "{\"user\":\"alice\"}\n"
                    responses {
                        response 200 description "Authenticated" body "{\n  \"ok\": true\n}",
                        response 401 description "Invalid credentials"
                    }
                    satisfies ("Access.LOGIN")
                }
            }
        }'''.replace(r"\n", "\n"),
        encoding="utf-8",
    )
    monkeypatch.delenv("USECASE_MODEL_ROOT", raising=False)
    monkeypatch.setattr(render, "find_plantuml_jar", lambda: pytest.fail("HTTP output needs no PlantUML"))
    output = tmp_path / "out"
    result = CliRunner().invoke(main, ["build", str(source), "--out", str(output), "--no-ocl"])

    assert result.exit_code == 0, result.output
    content = (output / "Api.http").read_text(encoding="utf-8")
    assert "@baseUrl = https://example.test/v1\n" in content
    assert "### login\n# Authenticate a user\n# for clients\n# Satisfies: Access.LOGIN" in content
    assert '# Response: 200\n# Authenticated\n# {\n#   "ok": true\n# }' in content
    assert "# Response: 401\n# Invalid credentials" in content
    assert 'POST {{baseUrl}}/login?return+to=%2Fmy+page%3Fx%3D1\nContent-Type: application/json\n\n{"user":"alice"}' in content
    assert list(output.iterdir()) == [output / "Api.http"]


def test_rest_example_builds_with_folder_input(tmp_path):
    source = Path(__file__).resolve().parents[1] / "03_models" / "Example.rest"
    folder = tmp_path / "models"
    folder.mkdir()
    (folder / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    output = tmp_path / "out"
    result = CliRunner().invoke(main, [
        "build", str(folder), "--out", str(output), "--output", "http", "--no-ocl",
    ])

    assert result.exit_code == 0, result.output
    text = (output / "Example.http").read_text(encoding="utf-8")
    assert "GET {{baseUrl}}/widgets?limit=10" in text
    assert "POST {{baseUrl}}/widgets" in text
    assert "# Response: 201" in text


def test_rest_latex_summarizes_endpoints(tmp_path):
    source = tmp_path / "Api.rest"
    source.write_text(
        '''RestApi Api {
            baseUrl "https://example.test/api"
            endpoints {
                endpoint list GET "/users/{userId}" {
                    description "List at 100% accuracy & safety"
                    query { parameter "sort_by" "a & b" }
                    responses { response 200, response 404 }
                },
                endpoint remove DELETE "/users/{userId}" {}
            }
        }''',
        encoding="utf-8",
    )
    output = tmp_path / "out"
    result = CliRunner().invoke(main, [
        "build", str(source), "--out", str(output), "--output", "latex", "--no-ocl",
    ])

    assert result.exit_code == 0, result.output
    assert {path.name for path in output.iterdir()} == {"Api.rest.tex"}
    fragment = (output / "Api.rest.tex").read_text(encoding="utf-8")
    assert r"List at 100\% accuracy \& safety" in fragment
    assert r"sort\_\allowbreak{}by=a+\%26+b" in fragment
    assert r"\{userId\}" in fragment
    assert "200, 404" in fragment
    assert "DELETE" in fragment
    assert r"\begin{longtable}" in fragment


def test_rest_rejects_top_level_description(tmp_path):
    source = tmp_path / "Api.rest"
    source.write_text(
        'RestApi Api { baseUrl "https://example.test" description "Old" '
        'endpoints { endpoint list GET "/items" {} } }',
        encoding="utf-8",
    )
    result = CliRunner().invoke(main, ["build", str(source), "--no-ocl"])
    assert result.exit_code != 0


def test_multiline_requirement_name_is_commented(tmp_path, monkeypatch):
    monkeypatch.delenv("USECASE_MODEL_ROOT", raising=False)
    (tmp_path / "Access.requirements").write_text(
        'ReqModel "Access\n### injected" { has { Requirement LOGIN { '
        'THE SYSTEM SHALL "authenticate users"; } } }', encoding="utf-8"
    )
    source = tmp_path / "Api.rest"
    source.write_text(
        'RestApi Api { baseUrl "https://example.test" endpoints { '
        'endpoint login GET "/login" { satisfies ("Access\n### injected.LOGIN") } } }',
        encoding="utf-8",
    )
    output = tmp_path / "out"

    result = CliRunner().invoke(main, ["build", str(source), "--out", str(output), "--no-ocl"])

    assert result.exit_code == 0, result.output
    content = (output / "Api.http").read_text(encoding="utf-8")
    assert "# Satisfies: Access\n# ### injected.LOGIN" in content
    assert "\n### injected" not in content


@pytest.mark.parametrize(
    "base, endpoints, error",
    [
        ("not-a-url", 'endpoint list GET "/items" {}', "baseUrl must be"),
        ("https://example.test:bad", 'endpoint list GET "/items" {}', "baseUrl must be"),
        ("https://example.test", 'endpoint list GET "items" {}', "Endpoint path"),
        ("https://example.test", 'endpoint list GET "/items?q=1" {}', "Endpoint path"),
        ("https://example.test", 'endpoint list GET "/items" { headers { header "Bad Name" "x" } }',
         "Invalid HTTP header name"),
        ("https://example.test", r'endpoint list GET "/items" { headers { header "X-Test" "ok\nInjected: x" } }',
         "Invalid value for HTTP header"),
        ("https://example.test", r'endpoint list POST "/items" { body "ok\n### injected" }',
         "Request body cannot contain"),
        ("https://example.test", 'endpoint list GET "/items" { responses { response 999 } }',
         "Response status"),
        ("https://example.test", 'endpoint list GET "/items" {}, endpoint list POST "/items" {}',
         "Duplicate endpoint name"),
        ("https://example.test", 'endpoint list GET "/items" { satisfies ("Access.MISSING") }',
         "Unknown Requirement"),
    ],
)
def test_rest_invalid_models_fail_without_writing(tmp_path, monkeypatch, base, endpoints, error):
    monkeypatch.delenv("USECASE_MODEL_ROOT", raising=False)
    source = tmp_path / "Invalid.rest"
    text = f'RestApi Api {{ baseUrl "{base}" endpoints {{ {endpoints} }} }}'
    source.write_text(text.replace(r"\n", "\n"), encoding="utf-8")
    output = tmp_path / "out"

    result = CliRunner().invoke(main, ["build", str(source), "--out", str(output), "--no-ocl"])

    assert result.exit_code != 0
    assert error in result.output
    assert not (output / "Invalid.http").exists()


def test_rest_does_not_claim_plantuml_support():
    source = Path(__file__).resolve().parents[1] / "03_models" / "Example.rest"
    with pytest.raises(ValueError, match="does not support PlantUML"):
        to_plantuml(build.load_model(source))
