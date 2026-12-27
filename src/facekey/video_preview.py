"""Play a local video through the FaceKey Blender receiver, without a webcam.

Frames are decoded in presentation order with PyAV. The transient preview is
silent and paced using the frames' source presentation timestamps; processing
may fall behind on slow hardware. No images or results are uploaded.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
from itertools import chain
import math
from pathlib import Path
import socket
import time

from facekey.geometry.measurements import DEFAULT_LIP_GAP_FULL_SCALE
from facekey.live_capture import DEFAULT_PORT, HOST, _send, make_packet
from facekey.tracking.detector import FaceDetector

WINDOW = "FaceKey video preview - Q to quit"


class SourceClock:
    """Track usable presentation timestamps, without inventing missing times."""

    def __init__(self) -> None:
        self.origin: float | None = None
        self.previous: float | None = None

    def observe(self, pts: int | None, time_base: Fraction | None) -> tuple[float | None, str]:
        if pts is None or time_base is None:
            return None, "missing"
        try:
            if time_base <= 0:
                return None, "invalid"
            timestamp = float(pts * time_base)
        except (OverflowError, TypeError, ValueError):
            return None, "invalid"
        if not math.isfinite(timestamp):
            return None, "invalid"
        if self.previous is not None:
            if timestamp == self.previous:
                return timestamp, "duplicate"
            if timestamp < self.previous:
                return timestamp, "non_monotonic"
        if self.origin is None:
            self.origin = timestamp
        self.previous = timestamp
        return timestamp, "valid"


def frames_from_offset(container, stream, start_seconds: float):
    """Yield decoded frames from a source-relative offset using actual PTS.

    Seek to a preceding keyframe and discard earlier decoded frames. The
    offset is relative to the first frame with a usable timestamp, not an
    index multiplied by an assumed frame rate. Frames with unknown timestamps
    before the boundary cannot be placed and are not included.
    """
    frames = iter(container.decode(stream))
    if start_seconds == 0:
        yield from frames
        return
    for first in frames:
        base = first.time_base or stream.time_base
        if first.pts is not None and base is not None and base > 0:
            target = first.pts * base + Fraction(str(start_seconds))
            break
    else:
        raise ValueError("Cannot seek: no frame has a usable source timestamp")
    if stream.time_base is not None and stream.time_base > 0:
        # The container uses the selected stream's time base for this offset.
        container.seek(math.floor(target / stream.time_base), stream=stream, backward=True)
        frames = iter(container.decode(stream))
    else:
        frames = chain([first], frames)
    started = False
    for frame in frames:
        if not started:
            base = frame.time_base or stream.time_base
            if frame.pts is None or base is None or base <= 0:
                continue
            if frame.pts * base < target:
                continue
            started = True
        yield frame
    if not started:
        raise ValueError("No video frames exist at or after the requested start time")


def run(video: str | Path, model: str | Path, *, port: int = DEFAULT_PORT,
        show_landmarks: bool = True, lip_gap_full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE,
        start_seconds: float = 0.0) -> None:
    """Stream estimated controls for a local video, without recording frames.

    An invalid, duplicate, or missing PTS sends a tracking-lost packet and is
    not treated as a fresh measurement. Playback keeps every decoded frame and
    may therefore lag behind the source timeline. Q or Escape cancels playback.
    """
    import av
    import cv2

    path = Path(video).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Video not found: {path}")
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    if not math.isfinite(lip_gap_full_scale) or lip_gap_full_scale <= 0:
        raise ValueError("Lip-gap full scale must be finite and positive")
    if not math.isfinite(start_seconds) or start_seconds < 0:
        raise ValueError("Start seconds must be finite and non-negative")

    clock = SourceClock()
    start = time.monotonic()
    wall_origin: float | None = None
    sequence = 0
    window_created = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            with FaceDetector(model) as detector, av.open(str(path)) as container:
                stream = next(iter(container.streams.video), None)
                if stream is None:
                    raise ValueError("The input has no video stream")
                cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
                window_created = True
                for frame in frames_from_offset(container, stream, start_seconds):
                    timestamp, timing = clock.observe(frame.pts, frame.time_base or stream.time_base)
                    if timing == "valid":
                        if wall_origin is None:
                            wall_origin = time.monotonic()
                        target = wall_origin + timestamp - clock.origin
                        # Pump the window while waiting, allowing interruption.
                        cancelled = False
                        while time.monotonic() < target:
                            delay_ms = max(1, min(30, int((target - time.monotonic()) * 1000)))
                            key = cv2.waitKey(delay_ms) & 0xFF
                            if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                                cancelled = True
                                break
                            if key in (ord("l"), ord("L")):
                                show_landmarks = not show_landmarks
                        if cancelled:
                            break

                    rgb = frame.to_ndarray(format="rgb24")
                    height, width = rgb.shape[:2]
                    found = detector.detect(rgb) if timing == "valid" else None
                    packet = make_packet(found, sequence, time.monotonic() - start,
                                         width=width, height=height,
                                         reason=None if timing == "valid" else "invalid_source_timing",
                                         lip_gap_full_scale=lip_gap_full_scale)
                    packet["source_timestamp_seconds"] = timestamp
                    packet["source_timing_status"] = timing
                    packet["source_pts"] = frame.pts
                    base = frame.time_base or stream.time_base
                    packet["source_time_base"] = ({"numerator": base.numerator, "denominator": base.denominator}
                                                  if base is not None else None)
                    _send(sock, port, packet)
                    sequence += 1

                    preview = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                    if show_landmarks and found is not None:
                        for x, y, _ in found.landmarks:
                            if math.isfinite(x) and math.isfinite(y) and 0 <= x < 1 and 0 <= y < 1:
                                cv2.circle(preview, (int(x * (width - 1)), int(y * (height - 1))),
                                           1, (50, 220, 100), -1)
                    label = ("Tracking" if packet["valid"] else "Tracking unavailable - pose held")
                    if timing != "valid":
                        label = f"Source timestamp {timing} - pose held"
                    cv2.putText(preview, label, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, .6,
                                (40, 230, 40) if packet["valid"] else (40, 80, 255), 2)
                    cv2.putText(preview, "Video preview (silent) | Q: quit | L: landmarks", (10, 50),
                                cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1)
                    jaw = packet["controls"]["jawOpen"]
                    lip = packet["controls"]["lipSeparation"]
                    jaw_text = f"{jaw:.2f}" if jaw is not None else "missing"
                    lip_text = f"{lip:.2f}" if lip is not None else "missing"
                    cv2.putText(preview, f"Jaw estimate: {jaw_text} | Lip-gap proxy control: {lip_text}",
                                (10, 75), cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1)
                    cv2.imshow(WINDOW, preview)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                        break
                    if key in (ord("l"), ord("L")):
                        show_landmarks = not show_landmarks
        finally:
            try:
                _send(sock, port, make_packet(None, sequence, time.monotonic() - start, "stopped",
                                               lip_gap_full_scale=lip_gap_full_scale))
            finally:
                if window_created:
                    cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, help="Local input video")
    parser.add_argument("--model", required=True, help="Existing local Face Landmarker .task model")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Local Blender receiver port")
    parser.add_argument("--start-seconds", type=float, default=0.0,
                        help="Start this many seconds after the first usable source PTS")
    parser.add_argument("--no-landmarks", action="store_true", help="Hide the landmark overlay initially")
    parser.add_argument("--lip-gap-full-scale", type=float, default=DEFAULT_LIP_GAP_FULL_SCALE)
    args = parser.parse_args()
    try:
        run(args.video, args.model, port=args.port, show_landmarks=not args.no_landmarks,
            lip_gap_full_scale=args.lip_gap_full_scale, start_seconds=args.start_seconds)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"FaceKey video preview: {error}\n")


if __name__ == "__main__":
    main()
