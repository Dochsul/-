import numpy as np
import pytest

from aina_avatar import worker
from aina_avatar.studio import AvatarStudio, AvatarUnavailable, check


def _mesh(cx=200, cy=220, r=80):
    """Fake 478-point mesh: an oval face, nose bridge in the middle, chin at the bottom."""
    pts = np.zeros((478, 2), np.float32)
    ang = np.linspace(0, 2 * np.pi, len(worker.FACE_OVAL), endpoint=False)
    for i, a in zip(worker.FACE_OVAL, ang):
        pts[i] = [cx + 0.8 * r * np.sin(a), cy - r * np.cos(a)]
    pts[worker.NOSE_MID] = [cx, cy]
    pts[worker.CHIN] = [cx, cy + r]
    return pts


def test_crop_box_follows_musetalk_rule():
    x1, y1, x2, y2 = worker.crop_box(_mesh(), 400, 400, extra_margin=10)
    assert y1 == 220 - 80 and y2 == 220 + 80 + 10  # top mirrored around the nose bridge, chin + margin
    assert 130 < x1 < 140 and 260 < x2 < 270


def test_boxes_are_smoothed_and_mask_covers_mouth_only():
    boxes = worker.smooth_boxes([(0, 0, 10, 10), (10, 10, 20, 20), (0, 0, 10, 10)], k=3)
    assert boxes[1] == (3, 3, 13, 13)
    m = worker.lower_face_mask(_mesh(), (400, 400))
    assert m[270, 200] > 0.9      # mouth area
    assert m[150, 200] == 0.0     # forehead untouched
    assert m[220, 30] == 0.0      # background untouched


def test_unavailable_without_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("AINA_AVATAR_HOME", str(tmp_path))
    monkeypatch.delenv("AINA_MUSETALK_ROOT", raising=False)
    monkeypatch.delenv("AINA_MUSETALK_MODELS", raising=False)
    monkeypatch.setenv("AINA_DATA_DIR", str(tmp_path / "data"))
    assert not check()[0]
    with pytest.raises(AvatarUnavailable):
        AvatarStudio().lipsync("a.png", "a.wav")
