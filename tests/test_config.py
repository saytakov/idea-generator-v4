import json
import re
import tomllib

import yaml

from conftest import REPO

READ_COMMANDS = {"ping", "check", "export", "rows"}
WRITE_COMMANDS = {"fix-headers", "write-drafts", "append-registry"}


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_tables_local_ignored():
    assert "config/tables.local.yaml" in read(".gitignore").splitlines()


def test_gitattributes_fix_line_endings():
    lines = read(".gitattributes").splitlines()
    assert "* text=auto eol=lf" in lines
    assert "*.cmd text eol=crlf" in lines


def tool_commands(rules: list) -> set:
    out = set()
    for entry in rules:
        m = re.fullmatch(r"Bash\(python tools/tables\.py ([a-z-]+)(?: \*)?\)", entry)
        if m:
            out.add(m.group(1))
    return out


def test_claude_permissions_cover_every_command():
    from tools import tables
    p = json.loads(read(".claude/settings.json"))["permissions"]
    all_commands = set(tables.build_parser()._subparsers._group_actions[0].choices)
    assert tool_commands(p["allow"]) == READ_COMMANDS
    assert tool_commands(p["ask"]) == WRITE_COMMANDS
    assert READ_COMMANDS | WRITE_COMMANDS == all_commands
    assert not any("mcp__sheets" in x for x in p["allow"] + p["ask"] + p["deny"])


def test_codex_rules_match_commands():
    text = read(".codex/rules/tables.rules")
    blocks = re.findall(r"prefix_rule\((.*?)\n\)", text, re.S)
    assert len(blocks) == 2
    found = {}
    for b in blocks:
        decision = re.search(r'decision = "(\w+)"', b).group(1)
        names = set(re.findall(r'"([a-z-]+)"', re.search(r"\[\"python\", \"tools/tables.py\", \[(.*?)\]\]", b).group(1)))
        found[decision] = names
    assert found == {"allow": READ_COMMANDS, "prompt": WRITE_COMMANDS}


def test_tables_example_keys():
    t = yaml.safe_load(read("config/tables.example.yaml"))
    assert set(t) == {"gateway_url", "key"}
    assert all(str(v).startswith("<") for v in t.values())


def test_no_google_cloud_leftovers():
    assert not (REPO / "config/codex-mcp.example.toml").exists()
    assert not (REPO / "docs/google-setup.md").exists()
    for f in ("README.md", "AGENTS.md", "docs/креатору.md", "docs/gateway-setup.md"):
        t = read(f)
        assert "sheetsmcp" not in t and "client_secret" not in t, f


def test_gateway_code_present_and_main_is_never_written():
    code = read("gateway/Code.gs")
    # писать можно только в «Черновики», «Реестр» и «Журнал»
    assert "WRITABLE_HEADERS = [SHEET_DRAFTS, SHEET_REGISTRY]" in code
    assert "READABLE = [SHEET_BASE, SHEET_OLD, SHEET_REGISTRY]" in code
    assert "actionWrite(req, who, SHEET_DRAFTS, 'top')" in code and "actionWrite(req, who, SHEET_REGISTRY, 'end')" in code


def test_agent_cannot_read_or_edit_key_file():
    deny = json.loads(read(".claude/settings.json"))["permissions"]["deny"]
    for tool in ("Read", "Edit", "Write"):
        assert f"{tool}(./config/tables.local.yaml)" in deny
