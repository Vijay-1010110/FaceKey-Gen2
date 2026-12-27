import json

import numpy as np

from facekey.dataset.session import Session


def test_session_roundtrip_and_exports_preserve_missing_values(tmp_path):
    session = Session("source.mp4", frames={0: {"timestamp_seconds": 0.04, "tracking_valid": True,
        "raw": {"mouth_width": 10.0}, "normalized": {"mouth_width": 0.5},
        "landmarks": [[0.1, 0.2, 0.3]], "blendshapes": {"jawOpen": 0.4}},
        1: {"timestamp_seconds": None, "tracking_valid": False, "raw": {}, "normalized": {}, "landmarks": None}})
    session.annotate(0, 1, "tongue_visible", "uncertain")
    path = tmp_path / "session.json"
    session.save(path)
    loaded = Session.load(path)
    assert loaded.annotations[1]["tongue_visible"] == "uncertain"
    loaded.export(tmp_path / "export")
    with np.load(tmp_path / "export" / "measurements.npz", allow_pickle=False) as data:
        assert np.isnan(data["timestamp_seconds"][1])
        assert np.isnan(data["landmarks"][1]).all()
        assert data["blendshape_names"].tolist() == ["jawOpen"]
        assert np.isnan(data["blendshapes"][1, 0])
    assert json.loads((tmp_path / "export" / "annotations.json").read_text())["0"]["tongue_visible"] == "uncertain"
