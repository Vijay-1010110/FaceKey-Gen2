"""Export side-by-side descriptive 2D proxies; never an accuracy score."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

from facekey.photo_evaluation import eye_apertures


def metrics(sample: dict) -> tuple[object, object, object]:
    if sample.get("status") != "detected":
        return None, None, None
    mouth = (sample.get("normalized_image_measurements") or {}).get("mouth_opening_center")
    eyes = eye_apertures(sample.get("landmarks_normalized"), sample.get("width_pixels"), sample.get("height_pixels"))
    return mouth, eyes.get("right_eye_gap") if eyes else None, eyes.get("left_eye_gap") if eyes else None


def roll_review(sample: dict) -> tuple[object, str]:
    """2D eye-line roll and a heuristic cue, never a reliability verdict."""
    mapping = sample.get("lip_gap_mapping") or {}
    roll = sample.get("roll_degrees", mapping.get("roll_degrees"))
    flags = sample.get("review_flags", mapping.get("review_flags"))
    if isinstance(roll, bool) or not isinstance(roll, (int, float)) or not math.isfinite(roll):
        return None, "unknown"
    if not isinstance(flags, list):
        return roll, "unknown"
    return roll, "large_in_plane_roll" if "large_in_plane_roll" in flags else "not_flagged"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--renders", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    photos = json.loads(args.photos.read_text(encoding="utf-8"))["samples"]
    renders = json.loads(args.renders.read_text(encoding="utf-8"))["samples"]
    if len(photos) != len(renders):
        raise ValueError("Input sets must have the same count and order")
    if any(Path(render["image"]).name != f"rig_{index:02d}.png" for index, render in enumerate(renders)):
        raise ValueError("Rendered images are missing or not in the expected numbered order")
    headers = ["reference_file", "render_file", "reference_detection", "render_detection",
               "reference_mouth_gap", "reference_right_eye_gap", "reference_left_eye_gap",
               "render_mouth_gap", "render_right_eye_gap", "render_left_eye_gap",
               "reference_roll_degrees", "reference_roll_review_heuristic",
               "render_roll_degrees", "render_roll_review_heuristic"]
    with args.output.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(headers)
        for photo, render in zip(photos, renders):
            writer.writerow([Path(photo["image"]).name, Path(render["image"]).name,
                             photo.get("status"), render.get("status"), *metrics(photo), *metrics(render),
                             *roll_review(photo), *roll_review(render)])


if __name__ == "__main__":
    main()
