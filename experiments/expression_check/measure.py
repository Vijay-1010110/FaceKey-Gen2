"""Compare projected landmarks at actual source PTS. This is a diagnostic only."""
import json
from pathlib import Path
import sys

import av
import numpy as np
from PIL import Image
from facekey.tracking.detector import FaceDetector
from facekey.geometry.measurements import measure_landmarks

ROOT = Path(__file__).resolve().parent
NAMES = ["gap", "width", "lid", "brow", "corner"]


def projected(detector, image):
    face = detector.detect(image)
    if face is None:
        return None
    h, w = image.shape[:2]
    pts = face.landmarks[:, :2] * [w, h]
    measured = measure_landmarks(face.landmarks, w, h)
    if not measured.tracking_valid:
        return None
    axis = pts[263] - pts[33]
    heights = (pts - pts[33]) @ [-axis[1], axis[0]] / (axis @ axis)
    # Central eyelids and upper brow contour, subject right then left.
    lid = (heights[145] - heights[159] + heights[374] - heights[386]) / 2
    brow = -(heights[105] + heights[334]) / 2
    corner = (heights[13] + heights[14] - heights[61] - heights[291]) / 2
    return [measured.normalized["mouth_opening_center"], measured.normalized["mouth_width"],
            lid, brow, corner]


def collect(folder, detector):
    samples = [json.loads(line) for line in (folder / "samples.jsonl").read_text().splitlines()]
    if folder == ROOT / "baseline":
        lookup = {s["pts"]: s for s in samples}
        with av.open(str(ROOT.parent / "video_references" / "oxfam_i_hear_you.mp4")) as video:
            for frame in video.decode(video=0):
                if frame.pts not in lookup:
                    continue
                sample = lookup.pop(frame.pts)
                assert abs(float(frame.pts * frame.time_base) - sample["seconds"]) < 1e-6
                sample["source"] = projected(detector, frame.to_ndarray(format="rgb24"))
                if not lookup:
                    break
        assert not lookup
    for sample in samples:
        image = Image.open(folder / f"{sample['i']}.png").convert("RGB")
        sample["render"] = projected(detector, np.asarray(image))
    (folder / "metrics.json").write_text(json.dumps(samples, indent=2))


def main():
    folders = [ROOT / name for name in sys.argv[1:]]
    with FaceDetector("assets/face_landmarker.task") as detector:
        for folder in folders:
            if not (folder / "metrics.json").exists():
                collect(folder, detector)
    rows = [json.loads((folder / "metrics.json").read_text()) for folder in folders]
    groups = []
    for group in zip(*rows, strict=True):
        assert len({s["pts"] for s in group}) == 1
        values = [group[0]["source"]] + [s["render"] for s in group]
        if None in values:
            print("Detection missing", group[0]["seconds"])
            continue
        groups.append(values)
        if group[0]["i"] < 14:
            print("%7.3f" % group[0]["seconds"], " | ".join(
                " ".join("%4d" % round(1000*x) for x in v) for v in values))
    data = np.array(groups)
    print(len(groups), NAMES, "units 1/1000 outer eye-corner distance")
    for i, folder in enumerate(folders):
        print(folder.name, "mean absolute difference",
              np.round(1000 * np.abs(data[:, 0] - data[:, i+1]).mean(axis=0), 2))
        print("correlation", [round(float(np.corrcoef(data[:, 0, j], data[:, i+1, j])[0, 1]), 2)
                              for j in range(len(NAMES))])


if __name__ == "__main__":
    main()
