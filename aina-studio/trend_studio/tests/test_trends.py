import pytest

from aina_trends import trends

CSV = """Контент,Название видео,Время публикации видео,Продолжительность,Просмотры,Средний процент просмотра (%)
Итого,,,,1000,
a1,Как дышать спокойно: упражнение для детей,"Dec 1, 2026",45,500,80.5
a2,Песенка про облачко,"Dec 2, 2026",120,300,61.0
a3,Длинный разбор с очень длинным названием про всё на свете и ещё немного слов сверху,"Dec 3, 2026",900,50,30.2
a4,Облачко и ёжик,"Dec 4, 2026",50,"1 200",77
"""


def test_studio_csv_report(tmp_path):
    p = tmp_path / "Table data.csv"
    p.write_text(CSV, encoding="utf-8")
    rows = trends.load_studio_csv(p)
    assert len(rows) == 4 and rows[3]["views"] == 1200  # total row skipped, "1 200" parsed
    rep = trends.report(rows, "test")
    assert rep["by_duration"][0]["group"].startswith("≤1") and rep["by_duration"][0]["n"] == 2
    assert all(g["weak"] for g in rep["by_duration"])  # n < 3 is flagged, not hidden
    assert rep["retention_by_duration"][0]["median"] > 70
    assert "Длительность" in trends.to_markdown(rep)


def test_public_needs_owner_key(monkeypatch):
    monkeypatch.delenv("AINA_YOUTUBE_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="AINA_YOUTUBE_API_KEY"):
        trends.fetch_public("детские песни")
    assert trends._iso_duration("PT1H2M3S") == 3723
