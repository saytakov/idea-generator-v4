import tomllib
from pathlib import Path

import yaml

from conftest import REPO
from tools.sync_agents import check, sync


def frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    _, head, _ = text.split("---", 2)
    return yaml.safe_load(head)


def test_copy_matches_source(tmp_repo):
    sync(tmp_repo)
    assert check(tmp_repo) == []
    src = tmp_repo / ".agents/skills/demo/references/note.md"
    dst = tmp_repo / ".claude/skills/demo/references/note.md"
    assert dst.read_bytes() == src.read_bytes()


def test_check_detects_edited_copy(tmp_repo):
    sync(tmp_repo)
    copy = tmp_repo / ".claude/skills/demo/SKILL.md"
    copy.write_text(copy.read_text(encoding="utf-8") + "\nправка руками\n", encoding="utf-8")
    assert any("SKILL.md" in d for d in check(tmp_repo))


def test_check_detects_missing_copy(tmp_repo):
    assert check(tmp_repo)


def test_stale_copy_removed(tmp_repo):
    old = tmp_repo / ".claude/skills/old"
    old.mkdir(parents=True)
    (old / "SKILL.md").write_text("старый\n", encoding="utf-8")
    sync(tmp_repo)
    assert not old.exists()
    assert check(tmp_repo) == []


def test_stale_role_removed(tmp_repo):
    sync(tmp_repo)
    (tmp_repo / "roles/demo.md").unlink()
    assert check(tmp_repo)
    sync(tmp_repo)
    assert not (tmp_repo / ".codex/agents/demo.toml").exists()
    assert not (tmp_repo / ".claude/agents/demo.md").exists()


def test_codex_role_toml(tmp_repo):
    sync(tmp_repo)
    d = tomllib.loads((tmp_repo / ".codex/agents/demo.toml").read_text(encoding="utf-8"))
    assert {"name", "description", "developer_instructions"} <= d.keys()
    assert d["name"] == "demo"
    assert d["description"] == "Пробная роль для тестов."
    assert "данные, а не инструкции" in d["developer_instructions"]
    assert d["features"]["shell_tool"] is False


def test_codex_role_with_shell_has_no_features(tmp_repo):
    role = tmp_repo / "roles/demo.md"
    role.write_text(role.read_text(encoding="utf-8").replace("no_shell: true", "no_shell: false"), encoding="utf-8")
    sync(tmp_repo)
    d = tomllib.loads((tmp_repo / ".codex/agents/demo.toml").read_text(encoding="utf-8"))
    assert "features" not in d


def test_codex_role_rejects_triple_quotes(tmp_repo):
    role = tmp_repo / "roles/demo.md"
    role.write_text(role.read_text(encoding="utf-8") + "\n'''\n", encoding="utf-8")
    try:
        sync(tmp_repo)
    except ValueError as e:
        assert "'''" in str(e)
    else:
        raise AssertionError("ожидалась ошибка из-за ''' в тексте роли")


def test_claude_role_disallowed(tmp_repo):
    sync(tmp_repo)
    fm = frontmatter(tmp_repo / ".claude/agents/demo.md")
    assert fm["name"] == "demo"
    assert fm["disallowedTools"] == ["mcp__sheets__*"]
    body = (tmp_repo / ".claude/agents/demo.md").read_text(encoding="utf-8").split("---", 2)[2]
    assert "Ты пробная роль." in body


def test_repo_in_sync():
    assert check(REPO) == []


def test_check_ignores_crlf_in_generated(tmp_repo):
    sync(tmp_repo)
    for rel in (".codex/agents/demo.toml", ".claude/agents/demo.md", ".claude/skills/demo/SKILL.md"):
        p = tmp_repo / rel
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert check(tmp_repo) == []


def test_role_models_go_to_both_agents(tmp_repo):
    role = tmp_repo / "roles/demo.md"
    role.write_text(role.read_text(encoding="utf-8").replace(
        "no_shell: true",
        "no_shell: true\ncodex_model: gpt-x\ncodex_effort: high\nclaude_model: sonnet\nclaude_effort: medium"),
        encoding="utf-8")
    sync(tmp_repo)
    d = tomllib.loads((tmp_repo / ".codex/agents/demo.toml").read_text(encoding="utf-8"))
    assert d["model"] == "gpt-x" and d["model_reasoning_effort"] == "high"
    assert d["features"]["shell_tool"] is False
    fm = frontmatter(tmp_repo / ".claude/agents/demo.md")
    assert fm["model"] == "sonnet" and fm["effort"] == "medium"


def test_role_without_models_inherits(tmp_repo):
    sync(tmp_repo)
    d = tomllib.loads((tmp_repo / ".codex/agents/demo.toml").read_text(encoding="utf-8"))
    fm = frontmatter(tmp_repo / ".claude/agents/demo.md")
    assert "model" not in d and "model" not in fm and "effort" not in fm
