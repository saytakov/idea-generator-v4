import json
import tomllib

import yaml

from conftest import REPO

WRITE_TOOLS = {"mcp__sheets__update_values", "mcp__sheets__insert_dimension", "mcp__sheets__append_values"}


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_codex_template_tools():
    d = tomllib.loads(read("config/codex-mcp.example.toml"))["mcp_servers"]["sheets"]
    assert d["url"] == "https://sheetsmcp.googleapis.com/mcp/v1"
    assert d["enabled_tools"] == ["get_spreadsheet", "get_values", "insert_dimension", "update_values", "append_values"]
    assert d["default_tools_approval_mode"] == "prompt"
    assert {t for t, v in d["tools"].items() if v["approval_mode"] == "auto"} == {"get_values", "get_spreadsheet"}
    assert d["scopes"] == ["https://www.googleapis.com/auth/spreadsheets"]


def test_codex_template_has_no_real_secret():
    oauth = tomllib.loads(read("config/codex-mcp.example.toml"))["mcp_servers"]["sheets"]["oauth"]
    assert oauth["client_id"].startswith("<") and oauth["client_secret"].startswith("<")


def test_claude_permissions():
    p = json.loads(read(".claude/settings.json"))["permissions"]
    assert {"mcp__sheets__get_values", "mcp__sheets__get_spreadsheet"} <= set(p["allow"])
    assert WRITE_TOOLS <= set(p["ask"])
    assert {"mcp__sheets__batch_clear_values", "mcp__sheets__update_formulas",
            "mcp__sheets__copy_sheet_to_another_spreadsheet"} <= set(p["deny"])


def test_tables_example_keys():
    t = yaml.safe_load(read("config/tables.example.yaml"))
    assert set(t) == {"main", "main_sheets", "drafts", "drafts_sheet", "registry", "registry_sheet", "author"}
    assert t["main_sheets"] == ["База идей", "Старая база идей"]
    assert t["drafts_sheet"] == "Черновики" and t["registry_sheet"] == "Реестр"


def test_tables_local_ignored():
    assert "config/tables.local.yaml" in read(".gitignore").splitlines()


def test_setup_doc_names_both_apis():
    doc = read("docs/google-setup.md")
    assert "sheets.googleapis.com" in doc and "sheetsmcp.googleapis.com" in doc
    assert "Приложение для компьютера" in doc


def test_gitattributes_fix_line_endings():
    lines = read(".gitattributes").splitlines()
    assert "* text=auto eol=lf" in lines
    assert "*.cmd text eol=crlf" in lines


def test_tables_example_has_placeholders():
    t = yaml.safe_load(read("config/tables.example.yaml"))
    assert all(str(t[k]).startswith("<") for k in ("main", "drafts", "registry"))
