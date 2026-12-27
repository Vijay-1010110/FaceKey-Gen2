"""Local offscreen render probe. Run from project root with PYTHONPATH=src."""
import argparse
import json
from pathlib import Path
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from facekey.model_viewer.app import FaceKeyInspector
from facekey.model_viewer.ipc import InspectorController

ROOT = Path(__file__).resolve().parent
VIDEO = ROOT.parent / "video_references"
MODEL = ROOT.parent / "avaturn_expression_v2" / "avaturn_lip_candidate_strict.glb"
PROBES = [35.1, 35.58, 36.04, 37.58, 38.04, 38.84, 40, 41.63, 48.18,
          82.63, 117.21, 130.97, 152.12, 154.54] + [54.0 + i * 2.37 for i in range(45)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--head", action="store_true", help="Check full head tracking and recovery from a preset")
    parser.add_argument("--landmarks", action="store_true", help="Use the expanded expression export")
    parser.add_argument("--analysis", type=Path)
    args = parser.parse_args()
    folder = ROOT / args.folder
    folder.mkdir(exist_ok=False)
    app = QApplication([])
    analysis = "oxfam_full_head.jsonl" if args.head else "oxfam_35_end_analysis.jsonl"
    if args.landmarks:
        analysis = "oxfam_expression.jsonl"
    window = FaceKeyInspector(str(MODEL), str(VIDEO / "oxfam_i_hear_you.mp4"), str(args.analysis or VIDEO / analysis))
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(1500, 900)
    window.show()
    controller = InspectorController(window)

    def wait(check):
        deadline = time.monotonic() + 60
        while not check():
            app.processEvents()
            time.sleep(.005)
            if time.monotonic() > deadline:
                raise TimeoutError(controller.status())

    def call(method, **params):
        result = []
        controller.dispatch(method, params, result.append)
        wait(lambda: result)
        if not isinstance(result[0], dict):
            raise ValueError(vars(result[0]))
        return result[0]

    wait(lambda: controller.status()["model_ready"] and window.player.duration() > 0)
    print(controller.status(), flush=True)
    call("set_view", zoom=1.22)
    call("set_response", response="direct")
    assert controller.status()["response"] == "direct"
    call("set_response", response="avaturn")
    probes = [22.605, 38.915, 64.524, 90.884, 96.64, 99.518] if args.head else PROBES
    if args.landmarks and args.head:
        probes += [35.1, 36.04, 37.58, 38.04, 40, 48.18, 82.63, 117.21, 130.97, 152.12]
        probes += [29.739, 82.583, 100.893, 82.541, 11.721]
    with (folder / "samples.jsonl").open("x") as out:
        for i, seconds in enumerate(probes):
            # Use the timeline independently of asynchronous player seeking.
            window._position_changed(round(seconds * 1000))
            if not window.current_sample or not window.current_sample["valid"]:
                continue
            src = window.current_sample["source"]
            shot = call("screenshot", target="model", path=str(folder / f"{i}.png"), max_width=512)
            assert shot["sample_source_timestamp_seconds"] == src["timestamp_seconds"]
            if args.head:
                if args.landmarks:
                    assert controller.status()["landmark_response"]
                assert controller.status()["head_rig"] and window.applied_head is not None
                print("Pose", seconds, window.applied_head, flush=True)
                call("set_head_gain", gain=0)
                call("screenshot", target="model", path=str(folder / f"fixed_{i}.png"), max_width=512)
                assert (folder / f"fixed_{i}.png").read_bytes() != (folder / f"{i}.png").read_bytes()
                call("set_head_gain", gain=1)
            print(json.dumps(dict(i=i, pts=src["source_pts"], seconds=src["timestamp_seconds"],
                                  applied={r.name: r.value.value() for r in window.rows.values()})),file=out)
    # Check the decoded video clock in normal playback separately. Screen
    # presentation and GPU latency are not measured by this probe.
    observed = []
    motions = []
    def check_frame(frame):
        if frame.isValid() and frame.startTime() >= 0 and window._last_index is not None:
            observed.append((frame.startTime(), window.times[window._last_index]))
            motions.append((window.applied_head, window.rows["lipSeparation"].value.value()))

    window.video_widget.videoSink().videoFrameChanged.connect(check_frame)
    call("seek", seconds=22.605 if args.head else 37.1)
    if args.head:
        call("preset", name="Worried", intensity=.24)
        assert controller.status()["mode"] == "preset"
    call("play")
    if args.head:
        wait(lambda: len(observed) >= 12)
        assert controller.status()["tracking"] and controller.status()["mode"] == "video"
    wait(lambda: len(observed) >= 48)
    call("pause")
    if args.head:
        # A title card interrupts the speaker at 24.149 s. Verify recovery
        # across the actual missing interval, without inventing poses.
        print("48th frame status", controller.status()["sample_status"])
        assert not controller.status()["tracking"]
        print("Distinct poses", len(set(h for h, _ in motions)), "lip weights", len(set(v for _, v in motions)))
        assert len(set(h for h, _ in motions)) > 10 and len(set(v for _, v in motions)) > 10
        call("set_head_gain", gain=0)
        call("set_morph", name="jawOpen", value=.3)
        call("follow_video")
        assert not window.rows["jawOpen"].override.isChecked() and window.head_gain.value() == 1
        wait(lambda: controller.status()["tracking"] and window.player.position() >= 26068)
        print("Recovery", controller.status()["sample_status"])
        call("pause")
    print("Decoded frame / pose timestamps", len(observed), "pairs, max difference (us)",
          max(abs(us - stamp * 1e6) for us, stamp in observed))
    (folder / "playback.json").write_text(json.dumps(observed))
    window.close()


if __name__ == "__main__":
    main()
