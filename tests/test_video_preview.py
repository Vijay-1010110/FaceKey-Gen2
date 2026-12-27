from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from facekey.video_preview import SourceClock, frames_from_offset


def test_source_clock_keeps_real_presentation_times_and_origin():
    clock = SourceClock()
    assert clock.observe(15, Fraction(1, 10)) == (1.5, "valid")
    assert clock.origin == 1.5
    assert clock.observe(17, Fraction(1, 10)) == (1.7, "valid")
    assert clock.observe(23, Fraction(1, 10)) == (2.3, "valid")


def test_missing_duplicate_invalid_and_decreasing_times_are_not_fabricated():
    clock = SourceClock()
    assert clock.observe(None, Fraction(1, 100)) == (None, "missing")
    assert clock.origin is None
    assert clock.observe(2, None) == (None, "missing")
    assert clock.observe(10, Fraction(1, 10)) == (1.0, "valid")
    assert clock.observe(10, Fraction(1, 10)) == (1.0, "duplicate")
    assert clock.observe(9, Fraction(1, 10)) == (0.9, "non_monotonic")
    assert clock.observe(11, Fraction(0, 1)) == (None, "invalid")
    assert clock.observe(12, Fraction(1, 10)) == (1.2, "valid")


def test_offset_seeks_then_discards_frames_before_real_source_time():
    stream = SimpleNamespace(time_base=Fraction(1, 10))
    frames = [SimpleNamespace(pts=pts, time_base=Fraction(1, 10))
              for pts in (15, 20, 24, 25, None, 26)]

    class Container:
        def __init__(self):
            self.seek_args = None

        def decode(self, selected):
            assert selected is stream
            return iter(frames)

        def seek(self, offset, *, stream, backward):
            self.seek_args = (offset, stream, backward)

    container = Container()
    selected = list(frames_from_offset(container, stream, 1.0))
    assert container.seek_args == (25, stream, True)
    assert [frame.pts for frame in selected] == [25, None, 26]


def test_offset_beyond_end_fails_without_inventing_time():
    import pytest

    stream = SimpleNamespace(time_base=Fraction(1, 10))
    class Container:
        def decode(self, selected):
            return iter([SimpleNamespace(pts=15, time_base=Fraction(1, 10))])

        def seek(self, *args, **kwargs):
            pass

    with pytest.raises(ValueError, match="No video frames"):
        list(frames_from_offset(Container(), stream, 10.0))


def test_video_stream_sends_valid_and_invalid_timing_without_a_camera(tmp_path, monkeypatch):
    import sys
    import facekey.video_preview as preview
    from facekey.live_capture import CONTROL_NAMES
    from facekey.tracking.detector import DetectionResult

    class Frame:
        def __init__(self, pts):
            self.pts = pts
            self.time_base = Fraction(1, 10)

        def to_ndarray(self, format):
            assert format == "rgb24"
            return np.zeros((8, 8, 3), dtype=np.uint8)

    class Container:
        streams = SimpleNamespace(video=[SimpleNamespace(time_base=Fraction(1, 10))])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def decode(self, stream):
            return iter([Frame(10), Frame(11), Frame(11), Frame(None)])

    class Detector:
        def __init__(self, model):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def detect(self, rgb):
            return DetectionResult(np.zeros((478, 3)), {name: 0.2 for name in CONTROL_NAMES})

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    cv2 = SimpleNamespace(
        WINDOW_NORMAL=1, COLOR_RGB2BGR=2, FONT_HERSHEY_SIMPLEX=3, WND_PROP_VISIBLE=4,
        namedWindow=lambda *args: None, waitKey=lambda *args: -1,
        cvtColor=lambda rgb, *args: rgb.copy(), putText=lambda *args: None,
        imshow=lambda *args: None, getWindowProperty=lambda *args: 1,
        destroyAllWindows=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "cv2", cv2)
    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=lambda path: Container()))
    monkeypatch.setattr(preview, "FaceDetector", Detector)
    monkeypatch.setattr(preview.socket, "socket", lambda *args: Socket())
    now = iter(range(1000))
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: float(next(now))))
    sent = []
    monkeypatch.setattr(preview, "_send", lambda sock, port, packet: sent.append(packet))
    video = tmp_path / "test.mp4"
    video.touch()
    preview.run(video, "unused.task", show_landmarks=False)

    assert [packet["source_timing_status"] for packet in sent[:-1]] == [
        "valid", "valid", "duplicate", "missing"]
    assert [packet["source_timestamp_seconds"] for packet in sent[:-1]] == [1.0, 1.1, 1.1, None]
    assert [packet["valid"] for packet in sent] == [True, True, False, False, False]
    assert sent[-1]["reason"] == "stopped"
