"""Focused checks for the heuristic roll cue in exported photo reports."""
import csv
import importlib.util
import json
from pathlib import Path
import sys


def load_tool(name: str):
    path = Path(__file__).parents[1] / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_contact_sheet_roll_annotation_distinguishes_unknown_and_review():
    sheet = load_tool("photo_contact_sheet")
    assert sheet.roll_annotation({}) == "In-plane roll: unknown"
    assert sheet.roll_annotation({"roll_degrees": -38.0, "review_flags": None}).endswith("(review unknown)")
    assert sheet.roll_annotation({"roll_degrees": -38.0, "review_flags": ["large_in_plane_roll"]}).endswith("(REVIEW > 30 deg)")
    assert "REVIEW" not in sheet.roll_annotation({"roll_degrees": 12.0, "review_flags": []})


def test_measurement_csv_keeps_observed_value_and_independent_roll_review(tmp_path, monkeypatch):
    report = load_tool("photo_measurement_report")
    photos = tmp_path / "photos.json"
    renders = tmp_path / "renders.json"
    output = tmp_path / "out.csv"
    photos.write_text(json.dumps({"samples": [
        {"image": "tilted.jpg", "status": "detected", "roll_degrees": -38.0,
         "review_flags": ["large_in_plane_roll"],
         "normalized_image_measurements": {"mouth_opening_center": 0.012}},
        {"image": "absent.jpg", "status": "no_face", "roll_degrees": None,
         "review_flags": None},
    ]}), encoding="utf-8")
    renders.write_text(json.dumps({"samples": [
        {"image": "rig_00.png", "status": "detected", "roll_degrees": 1.0, "review_flags": []},
        {"image": "rig_01.png", "status": "no_face", "roll_degrees": None, "review_flags": None},
    ]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["report", "--photos", str(photos), "--renders", str(renders), "--output", str(output)])
    report.main()
    with output.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows[0]["reference_mouth_gap"] == "0.012"
    assert rows[0]["reference_roll_degrees"] == "-38.0"
    assert rows[0]["reference_roll_review_heuristic"] == "large_in_plane_roll"
    assert rows[0]["render_roll_review_heuristic"] == "not_flagged"
    assert rows[1]["reference_roll_review_heuristic"] == "unknown"
    assert rows[1]["render_roll_review_heuristic"] == "unknown"
