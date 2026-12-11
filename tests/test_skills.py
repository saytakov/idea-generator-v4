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
    assert "python tools/tables.py write-drafts" in t and "python tools/tables.py append-registry" in t
    assert "не записаны" in t
    assert "Сейчас попрошу разрешение записать" in t


def test_settings_values():
    s = yaml.safe_load(read(REPO / "config/settings.yaml"))
    assert s == {
        "ideas_default": 10, "internal_share": 0.6, "non_product_max": 1, "max_per_organ": 1,
        "non_ai_share_max": 0.5, "hunger_days": 30, "reserve": 4, "mini_scout_rounds": 1,
        "mode": "подагенты", "scouts": 3, "researchers": 3, "max_parallel": 4,
        "scout_searches_per_direction": 12, "scout_pages_per_direction": 6, "findings_per_direction": 6,
        "research_searches_per_idea": 6, "research_pages_per_idea": 3, "assessor_searches_per_idea": 2,
        "budget_searches": 2,
    }


def test_team_profile_is_broad():
    t = read(REPO / "config/team.md").lower()
    assert "внедряем ии в процессы" in t
    for kind in ["прогноз", "рекомендац", "ассистент", "сервис для жителей", "разработ"]:
        assert kind in t, kind


def test_contractor_budget_order():
    t = read(REPO / "config/contractor.md")
    assert t.index("ЕИС") < t.index("1–2 поиска в интернете")
    assert "budget_searches" in t


def test_codex_project_config():
    d = tomllib.loads(read(REPO / ".codex/config.toml"))
    assert d["web_search"] == "live"
    assert d["agents"]["max_concurrent_threads_per_session"] == 4


def test_selection_rules():
    t = read(GEN / "references/selection.md")
    for phrase in ["вне квоты", "`non_product_max`", "не больше 1 идеи", "`max_per_organ`", "меньше идей в реестре",
                   "`non_ai_share_max`", "`reserve`", "мини-разведк", "`mini_scout_rounds`", "другому направлению"]:
        assert phrase in t, phrase
    assert "по порядку в `data/organs.yaml`" not in t


def test_skill_steps_in_order():
    t = read(GEN / "SKILL.md")
    heads = re.findall(r"^## Шаг (\d+)\. (.+)$", t, re.M)
    assert [int(n) for n, _ in heads] == list(range(1, len(heads) + 1))
    words = ["Запрос", "Выгрузка", "План", "Разведка", "Эскиз", "Отсев", "Отбор", "Проработка",
             "Финальная сверка", "Замены", "Запись"]
    titles = [title for _, title in heads]
    pos = [next(i for i, title in enumerate(titles) if title.startswith(w)) for w in words]
    assert pos == sorted(pos)


def test_skill_ranges_and_index():
    t = read(GEN / "SKILL.md")
    for phrase in ["python tools/tables.py check", "python tools/tables.py export runs/", "base.tsv", "old.tsv", "registry.tsv",
                   "указатель", "`runs/", "drafts.json", "registry.json", "42 значения", "8"]:
        assert phrase in t, phrase
    assert "A:AO" not in t and "A1:G1" not in t


def test_skill_stops_on_old_header():
    t = read(GEN / "SKILL.md")
    assert "нет столбца «Направление»" in t and "проверь, что всё работает" in t


def test_runs_ignored_by_git():
    assert "runs/" in read(REPO / ".gitignore").splitlines()


def test_settings_keys_used_and_old_keys_gone():
    keys = yaml.safe_load(read(REPO / "config/settings.yaml"))
    text = "".join(read(p) for p in [GEN / "SKILL.md", *sorted((GEN / "references").glob("*.md"))])
    for key in keys:
        assert f"`{key}`" in text, key
    for old in ["part_rows", "replace_attempts", "product_share_min"]:
        assert old not in text, old


def test_modes_words():
    t = read(GEN / "references/modes.md")
    assert all(w in t for w in ["«сам»", "«без подагентов»", "«экономно»", "«подагенты»"])
    alone = t.split("## Режим «сам»", 1)[1]
    assert "`roles/scout.md`" in alone and "разведк" in alone


def test_named_organ_rules():
    s = read(GEN / "references/selection.md")
    assert "Назван орган" in s and "по областям этого органа" in s and "предел на орган снимается" in s
    assert "спроси креатора" in read(GEN / "SKILL.md")


def test_skill_runs_check_and_reports_errors():
    t = read(GEN / "SKILL.md")
    assert "Всё готово." in t and "перескажи" in t
    c = read(SKILLS / "check-setup/SKILL.md")
    assert "столбец E — «Название»" in c and "Ключ не подошёл" in c


def test_failed_write_is_reported_honestly():
    t = read(GEN / "SKILL.md")
    assert "Идеи не сохранены в «Черновиках»" in t
    assert "повтор того же файла дубль не создаёт" in t
    assert "Перечитай реестр" in t


def test_check_setup_writes_headers_through_fix_command():
    t = read(SKILLS / "check-setup/SKILL.md")
    assert "python tools/tables.py check" in t and "python tools/tables.py fix-headers" in t
    assert "42 столбца" in t and "8" in t
    assert t.index("python tools/tables.py check") < t.index("python tools/tables.py fix-headers")


def test_check_setup_appends_only_missing_columns():
    t = read(SKILLS / "check-setup/SKILL.md")
    assert "дописывает только недостающие столбцы" in t
    assert "Остальные ячейки шапки и строки с идеями она не трогает" in t


def test_setup_doc_protects_main_table_by_rights():
    t = read(REPO / "docs/gateway-setup.md")
    assert "«Читатель»" in t and "Viewer" in t and "Google не даст" in t
    assert "KEYS" in t and "MAIN_ID" in t and "DRAFTS_ID" in t and "«Все»" in t


def test_codex_project_main_model():
    d = tomllib.loads(read(REPO / ".codex/config.toml"))
    assert d["model"] == "gpt-6.2-sol" and d["model_reasoning_effort"] == "medium"


def test_report_step_before_table_write():
    t = read(GEN / "SKILL.md")
    assert "references/report.md" in t
    assert t.index("Отчёт в файл") < t.index("python tools/tables.py write-drafts runs/")
    assert "ещё не записаны" in t


def test_report_template_sections():
    t = read(GEN / "references/report.md")
    for phrase in ["reports/", "🟢", "🟡", "🔴", "## Отклонённые как повторы", "**Проблема.**", "**Решение.**", "**Источники:**",
                   "| № | Оценка | Направление | Орган | Трек | Идея |", "**Живой пример.**", "**Похожие идеи:**"]:
        assert phrase in t, phrase


def test_reports_are_kept_in_git():
    # отчёты прогонов лежат в репозитории как пример для показа
    lines = [l.strip().rstrip("/") for l in read(REPO / ".gitignore").splitlines()]
    assert "reports" not in lines
    assert "runs" in lines


def test_skill_passes_today_and_drops_undated():
    t = read(GEN / "SKILL.md")
    assert t.count("сегодняшнюю дату") >= 3
    assert "без даты" in t


def test_index_rows_keep_positions():
    t = read(GEN / "SKILL.md")
    assert "номер строки листа" in t and "Б-?" in t
    assert "пустые строки пропущены, но номера сохранены" in t


def test_selection_handles_dead_ends():
    t = read(GEN / "references/selection.md")
    for phrase in ["Задания разведки", "второй волной", "другой подходящий орган", "Тупик",
                   "подрядчик тоже делает решения с ИИ", "Мини-разведка"]:
        assert phrase in t, phrase


def test_replacement_numbering():
    t = read(GEN / "SKILL.md")
    assert "номер отсеянной" in t and "по порядку строк" in t


def test_contractor_search_count():
    t = read(REPO / "config/contractor.md")
    assert "поиском не считается" in t and "«не найдены»" in t and "не нашлись" not in t


def test_commands_in_docs_exist():
    import re as _re
    from tools import tables
    commands = set(tables.build_parser()._subparsers._group_actions[0].choices)
    files = [*SKILLS.rglob("*.md"), REPO / "AGENTS.md", REPO / "README.md", REPO / "docs/gateway-setup.md",
             REPO / "docs/креатору.md", *(REPO / "roles").glob("*.md")]
    for f in files:
        for cmd in _re.findall(r"tools/tables\.py ([a-z][a-z-]*)", read(f)):
            assert cmd in commands, f"{f.name}: нет команды {cmd}"


def test_no_mcp_sheets_left():
    for f in [*SKILLS.rglob("*.md"), *(REPO / "roles").glob("*.md"), REPO / "AGENTS.md", REPO / ".claude/settings.json"]:
        t = read(f)
        assert "mcp__sheets" not in t and "get_values" not in t and "insert_dimension" not in t, f.name
