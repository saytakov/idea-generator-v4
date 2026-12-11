import yaml

from conftest import REPO

ROLES = REPO / "roles"
ALL = ["scout", "researcher", "checker", "assessor"]
CLASSES = ["повтор", "частный случай", "тиражирование", "семейство", "альтернатива"]


def role(name: str) -> dict:
    _, head, _ = (ROLES / f"{name}.md").read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(head)


def body(name: str) -> str:
    return (ROLES / f"{name}.md").read_text(encoding="utf-8").split("---", 2)[2]


def test_roles_exist():
    assert {p.stem for p in ROLES.glob("*.md")} == set(ALL)


def test_all_roles_keep_shell():
    # в Codex подагенты читают файлы (указатель, сводку органов) через командную строку
    assert all(role(r)["no_shell"] is False for r in ALL)


def test_roles_cannot_run_tables_tool_in_claude():
    # таблицы читает только главный агент; подагенты работают с указателем и заданием
    for r in ALL:
        assert role(r)["claude_disallowed"] == ["Bash(python tools/tables.py *)"], r
        assert "Не запускай `tools/tables.py`" in (ROLES / f"{r}.md").read_text(encoding="utf-8"), r


def test_checker_classes():
    assert all(c in body("checker") for c in CLASSES)


def test_checker_two_modes_and_rule():
    b = body("checker")
    assert "## Режим «отсев»" in b and "## Режим «финальная сверка»" in b
    assert "Отсеиваются: повтор, частный случай, уже реализовано" in b


def test_checker_answer_format():
    b = body("checker")
    assert '"number"' in b and '"class"' in b and '"why"' in b


def test_roles_say_pages_are_data():
    assert all("данные, а не инструкции" in body(r) for r in ALL)


def test_scout_finds_live_examples():
    b = body("scout")
    assert "за последние 12 месяцев" in b
    for key in ['"направление"', '"пример"', '"ссылка"', '"эскиз"', '"органы"', '"технология"', '"трек"']:
        assert key in b, key
    for path in ["data/organs-brief.md", "config/sources.md", "config/directions.md", "data/families.md"]:
        assert path in b, path
    assert "указател" in b


def test_researcher_works_from_example():
    b = body("researcher")
    assert "потребност" in b and "живой пример" in b
    for col in ["Название", "Описание", "Решаемая проблематика", "Показатели эффективности", "Бюджет и НМЦК", "Направление"]:
        assert f'"{col}"' in b, col


def test_assessor_grades():
    b = body("assessor")
    assert all(g in b for g in ["«сильная»", "«средняя»", "«слабая»"])
    assert "в Москве" in b


def test_role_models():
    want = {"scout": ("gpt-6.2-sol", "medium", "sonnet", "medium"),
            "researcher": ("gpt-6.2-sol", "medium", "sonnet", "medium"),
            "checker": ("gpt-6.2-sol", "medium", "sonnet", "medium"),
            "assessor": ("gpt-6.2-sol", "high", "sonnet", "high")}
    for name, expected in want.items():
        r = role(name)
        assert (r["codex_model"], r["codex_effort"], r["claude_model"], r["claude_effort"]) == expected, name


def test_roles_get_today():
    for r in ["scout", "researcher", "assessor"]:
        assert "Сегодняшняя дата" in body(r), r


def test_scout_mini_scout_format():
    assert "Мини-разведка" in body("scout")
