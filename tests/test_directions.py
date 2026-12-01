import re

import yaml

from conftest import REPO

DIRECTIONS = ["Рутина сотрудников органа", "Сервисы для жителей", "Досуг, культура, туризм, образование",
              "Разработка и процессы ДИТ", "Город и инфраструктура", "Новое на рынке"]


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def test_six_directions_in_order():
    found = re.findall(r"^## \d\. (.+)$", read("config/directions.md"), re.M)
    assert found == DIRECTIONS


def test_directions_have_examples():
    t = read("config/directions.md")
    assert "AR-зоопарк" in t and "автотестировщик" in t.lower()
    assert "вне квоты" in t


def test_sources_cover_old_and_new_sites():
    t = read("config/sources.md")
    for domain in ["oecd-opsi.org", "govtech.com", "tadviser.ru", "ict.moscow", "habr.com", "vc.ru",
                   "techcrunch.com", "news.ycombinator.com", "mos.ru", "data.mos.ru", "zakupki.gov.ru",
                   "poisktenderov.ru", "i.moscow", "smartcitiesdive.com", "museumnext.com"]:
        assert domain in t, domain


def brief_rows() -> dict[str, list[str]]:
    rows = {}
    for line in read("data/organs-brief.md").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] not in ("Код", "---"):
            rows[cells[0]] = cells
    return rows


def test_brief_has_every_organ_with_product():
    organs = yaml.safe_load(read("data/organs.yaml"))
    rows = brief_rows()
    assert set(rows) == {o["code"] for o in organs}
    for o in organs:
        product = rows[o["code"]][2]
        if not o["product"]:
            assert product == "—", o["code"]
        else:
            assert product.startswith(o["product"]), o["code"]
            assert ("(частично)" in product) == bool(o["partial"]), o["code"]


def test_brief_has_5_to_8_areas():
    for code, cells in brief_rows().items():
        areas = [a for a in cells[3].split("; ") if a.strip()]
        assert 5 <= len(areas) <= 8, (code, len(areas))
