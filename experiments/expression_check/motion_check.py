"""Local playback diagnostics. Run with PYTHONPATH=src. No edits to the recording."""
from pathlib import Path

import numpy as np

from facekey.model_viewer.app import read_analysis
from facekey.model_viewer.motion import MotionTrack


def main():
    path = Path(__file__).resolve().parents[1] / "video_references" / "oxfam_expression.jsonl"
    _, frames, times, _, _ = read_analysis(path)
    reference = MotionTrack(frames, times, True, 140)
    valid = np.array([f["valid"] for f in frames])
    steady = valid[2:] & valid[1:-1] & valid[:-2] & (reference.sections[2:] == reference.sections[:-2])
    print("Valid observations, bridged samples", valid.sum(), reference.bridged.sum())
    # This clip has uniform PTS intervals. Second differences compare
    # motion roughness at the same samples, not amount of tracking error.
    assert np.allclose(np.diff(times), np.diff(times)[0])
    before, after = reference.base, reference.base + .70*reference.change
    for name in ["jawOpen", "lipSeparation", "mouthSmileLeft", "browInnerUp", "eyeBlinkLeft", -3, -2, -1]:
        j = reference.names.index(name) if isinstance(name, str) else name
        means = [abs(np.diff(v[:, j], 2)[steady]).mean() for v in (before, after)]
        print(name, "mean absolute second difference", *np.round(means, 5),
              "reduction %", round(100*(1-means[1]/means[0]), 2))
    # Hide one or two samples at regular intervals. Compare display-layer
    # interpolation and a simple last-pose hold against the intact trajectory.
    masked = list(frames)
    withheld = []
    for i in range(10, len(times)-4, 19):
        n = 1 + i % 2
        if not valid[i-1:i+n+1].all() or reference.sections[i-1] != reference.sections[i+n]:
            continue
        for j in range(i, i+n):
            masked[j] = dict(valid=False, head=None, raw={}, held={})
            withheld.append(j)
    held = MotionTrack(masked, times, True, 0)
    repaired = MotionTrack(masked, times, True, 140)
    assert repaired.bridged[withheld].all()
    print("Temporarily hidden samples", len(withheld))
    for track in (held, repaired):
        error = abs((track.base + .70*track.change - after)[withheld])
        print("hold" if track is held else "repair", "mean absolute deviation, control units / degrees",
              round(error[:, :-3].mean(), 5), round(error[:, -3:].mean(), 5))


if __name__ == "__main__":
    main()
