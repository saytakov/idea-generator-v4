"""Копии скиллов и ролей для второго агента.

Источник скиллов — `.agents/skills/` (его читает Codex), источник ролей — `roles/*.md`.
Программа делает:
- `.claude/skills/` — точную копию скиллов для Claude Code;
- `.codex/agents/<имя>.toml` — роли подагентов для Codex;
- `.claude/agents/<имя>.md` — роли подагентов для Claude Code.

Руками эти копии не правятся. Запуск: `python tools/sync_agents.py` — обновить,
`python tools/sync_agents.py --check` — только проверить (код выхода 1 при расхождении).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import yaml

SKILLS_SRC = Path(".agents/skills")
ROLES_SRC = Path("roles")
SKILLS_COPY = Path(".claude/skills")
CODEX_AGENTS = Path(".codex/agents")
CLAUDE_AGENTS = Path(".claude/agents")
MANAGED = (SKILLS_COPY, CODEX_AGENTS, CLAUDE_AGENTS)


def _read_role(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        raise ValueError(f"{path}: нет заголовка YAML")
    _, head, body = text.split("---", 2)
    meta = yaml.safe_load(head) or {}
    for key in ("name", "description"):
        if not meta.get(key):
            raise ValueError(f"{path}: в заголовке нет поля {key}")
    return meta, body.strip("\n") + "\n"


def _codex_toml(meta: dict, body: str, source: Path) -> bytes:
    if "'''" in body:
        raise ValueError(f"{source}: в тексте роли есть ''' — так его нельзя записать в TOML")
    lines = [
        "# Сделано tools/sync_agents.py из roles/ — руками не править.",
        f"name = {json.dumps(meta['name'], ensure_ascii=False)}",
        f"description = {json.dumps(meta['description'], ensure_ascii=False)}",
    ]
    for source_key, key in (("codex_model", "model"), ("codex_effort", "model_reasoning_effort")):
        if meta.get(source_key):
            lines.append(f"{key} = {json.dumps(meta[source_key])}")
    lines.append(f"developer_instructions = '''\n{body}'''")
    if meta.get("no_shell"):
        lines += ["", "[features]", "shell_tool = false"]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _claude_md(meta: dict, body: str) -> bytes:
    head = {"name": meta["name"], "description": meta["description"]}
    for source_key, key in (("claude_model", "model"), ("claude_effort", "effort")):
        if meta.get(source_key):
            head[key] = meta[source_key]
    if meta.get("claude_disallowed"):
        head["disallowedTools"] = list(meta["claude_disallowed"])
    dumped = yaml.safe_dump(head, allow_unicode=True, sort_keys=False)
    return f"---\n{dumped}---\n\n{body}".encode("utf-8")


def expected(repo: Path) -> dict[Path, bytes]:
    """Все файлы, которые должны лежать в управляемых папках, с их содержимым."""
    out: dict[Path, bytes] = {}
    src = repo / SKILLS_SRC
    if src.exists():
        for f in sorted(p for p in src.rglob("*") if p.is_file()):
            out[SKILLS_COPY / f.relative_to(src)] = f.read_bytes()
    roles = repo / ROLES_SRC
    if roles.exists():
        for f in sorted(roles.glob("*.md")):
            meta, body = _read_role(f)
            out[CODEX_AGENTS / f"{meta['name']}.toml"] = _codex_toml(meta, body, f)
            out[CLAUDE_AGENTS / f"{meta['name']}.md"] = _claude_md(meta, body)
    return out


def _present(repo: Path) -> set[Path]:
    found: set[Path] = set()
    for d in MANAGED:
        base = repo / d
        if base.exists():
            found |= {p.relative_to(repo) for p in base.rglob("*") if p.is_file()}
    return found


def _lf(data: bytes) -> bytes:
    """Git на Windows может вернуть файлы с переводами строк CRLF — их не считаем расхождением."""
    return data.replace(b"\r\n", b"\n")


def check(repo: Path) -> list[str]:
    """Расхождения копий с источником; пустой список — всё согласовано."""
    want = expected(repo)
    diffs = []
    for rel, data in want.items():
        p = repo / rel
        if not p.exists():
            diffs.append(f"нет файла: {rel.as_posix()}")
        elif _lf(p.read_bytes()) != _lf(data):
            diffs.append(f"отличается от источника: {rel.as_posix()}")
    for rel in sorted(_present(repo) - set(want)):
        diffs.append(f"лишний файл: {rel.as_posix()}")
    return diffs


def sync(repo: Path) -> list[Path]:
    """Привести копии к источнику; вернуть записанные файлы."""
    want = expected(repo)
    for rel in _present(repo) - set(want):
        (repo / rel).unlink()
    for d in MANAGED:
        base = repo / d
        if base.exists():
            for sub in sorted((p for p in base.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
                if not any(sub.iterdir()):
                    sub.rmdir()
    written = []
    for rel, data in want.items():
        p = repo / rel
        if not p.exists() or p.read_bytes() != data:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            written.append(p)
    return written


def main(argv: list[str]) -> int:
    repo = Path(__file__).resolve().parents[1]
    if "--check" in argv:
        diffs = check(repo)
        for d in diffs:
            print(d)
        if diffs:
            print("Копии разошлись с источником: запусти python tools/sync_agents.py")
            return 1
        print("Копии скиллов и ролей согласованы.")
        return 0
    for p in sync(repo):
        print(f"записан {p.relative_to(repo).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
