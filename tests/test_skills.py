import re
import tomllib

import yaml

from conftest import REPO

SKILLS = REPO / ".agents/skills"
GEN = SKILLS / "generate-ideas"


def skills():
    return sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists())


def frontmatter(path):
    _, head, _ = path.read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(head)


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_expected_skills_present():
    assert {"generate-ideas", "check-setup"} <= {s.name for s in skills()}


def test_skill_frontmatter():
    for s in skills():
        fm = frontmatter(s / "SKILL.md")
        assert fm["name"] == s.name
        assert re.fullmatch(r"[a-z0-9-]{1,64}", fm["name"])
        assert 0 < len(fm["description"]) <= 1024


def test_referenced_files_exist():
    for s in skills():
        for ref in re.findall(r"((?:\.\./[\w-]+/)?references/[\w.-]+\.md)", read(s / "SKILL.md")):
            assert (s / ref).resolve().exists(), f"{s.name}: нет {ref}"


def test_repo_files_mentioned_exist():
    for s in skills():
        for ref in re.findall(r"`((?:config|data|roles|docs)/[\w./-]+\.(?:md|yaml|toml))`", read(s / "SKILL.md")):
            if ref.endswith("tables.local.yaml"):
                continue
            assert (REPO / ref).exists(), f"{s.name}: нет {ref}"


def test_skill_mentions_main_read_only():
    assert "основную таблицу не изменять" in read(GEN / "SKILL.md").lower()


def test_skill_asks_before_write():
    t = read(GEN / "SKILL.md")
    assert "insert_dimension" in t and "update_values" in t and "append_values" in t
    assert "не записаны" in t


def test_settings_values():
    s = yaml.safe_load(read(REPO / "config/settings.yaml"))
    assert s["ideas_default"] == 10 and s["internal_share"] == 0.6 and s["product_share_min"] == 0.7
    assert s["max_per_organ"] == 2 and s["mode"] == "подагенты" and s["researchers"] == 3
    assert s["part_rows"] == 100 and s["hunger_days"] == 30 and s["replace_attempts"] == 3


def test_codex_project_config():
    d = tomllib.loads(read(REPO / ".codex/config.toml"))
    assert d["web_search"] == "live"
    assert d["agents"]["max_concurrent_threads_per_session"] == 4


def test_selection_rules():
    t = read(GEN / "references/selection.md")
    for phrase in ["ceil(0,7·N)", "round(0,6·N)", "не больше 2", "любой орган с продуктом", "по порядку в `data/organs.yaml`"]:
        assert phrase in t, phrase


def test_modes_words():
    t = read(GEN / "references/modes.md")
    assert all(w in t for w in ["«сам»", "«без подагентов»", "«экономно»", "«подагенты»"])


def test_named_organ_fallback_stays_in_organ():
    t = read(GEN / "SKILL.md")
    assert "назвал орган — запасной ход только для этого органа" in t
    assert "спроси креатора" in t


def test_skill_checks_old_base_header_and_read_errors():
    t = read(GEN / "SKILL.md")
    assert "'Старая база идей'!A1:V1" in t
    assert "вернуло ошибку" in t


def test_race_is_reported_honestly():
    t = read(GEN / "SKILL.md")
    assert "не сохранены в «Черновиках»" in t
    assert "перечитай реестр" in t


def test_check_setup_adds_missing_columns_before_header():
    t = read(SKILLS / "check-setup/SKILL.md")
    assert "columnCount" in t and "41" in t
    assert t.index("insert_dimension") < t.index("update_values")


def test_setup_doc_warns_about_shared_main_table():
    t = read(REPO / "docs/google-setup.md")
    assert "подтверждения" in t and "своя копия" in t


def test_codex_project_main_model():
    d = tomllib.loads(read(REPO / ".codex/config.toml"))
    assert d["model"] == "gpt-6.2-sol" and d["model_reasoning_effort"] == "medium"


def test_report_step_before_table_write():
    t = read(GEN / "SKILL.md")
    assert "references/report.md" in t
    assert t.index("Отчёт в файл") < t.index("`insert_dimension`")
    assert "ещё не записаны" in t


def test_report_template_sections():
    t = read(GEN / "references/report.md")
    for phrase in ["reports/", "🟢", "🟡", "🔴", "## Отклонённые как повторы", "**Проблема.**", "**Решение.**", "**Источники:**"]:
        assert phrase in t, phrase


def test_reports_ignored_by_git():
    assert "reports/" in read(REPO / ".gitignore").splitlines()
