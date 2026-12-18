import pytest
from PIL import Image

from aina_image import studio


def test_styled_prompt_and_unknown_style():
    assert "3D CGI" in studio.styled("a hedgehog", "cgi_family")
    with pytest.raises(ValueError):
        studio.styled("x", "pixelart")


def test_sizes_are_multiples_of_16():
    for w, h in studio.SIZES.values():
        assert w % 16 == 0 and h % 16 == 0


def test_contact_sheet(tmp_path):
    ps = []
    for i, c in enumerate(["red", "green", "blue", "white"]):
        p = tmp_path / f"{i}.png"
        Image.new("RGB", (300, 300), c).save(p)
        ps.append(str(p))
    out = studio.contact_sheet(ps, ["a", "b", "c", "d"], tmp_path / "s.png", cols=2, cell=200)
    assert Image.open(out).size == (400, 480)


def test_check_reports_missing_install(monkeypatch):
    monkeypatch.setenv("AINA_ML_PYTHON", "/nonexistent/python")
    assert studio.check()[0] is False
