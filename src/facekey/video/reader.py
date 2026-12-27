"""Memory-bounded, presentation-order video access using PyAV.

The initial indexing pass decodes the video to obtain actual per-frame PTS.
Frames without timestamps stay missing instead of being assigned an FPS-based
estimate. Backward navigation replays from the beginning; this favors exact
frame identity even with variable frame rates and repeated/missing timestamps.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable

import av
import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class VideoMetadata:
    path: str
    width: int
    height: int
    nominal_fps: float | None
    duration_seconds: float | None
    frame_count: int


@dataclass(frozen=True)
class DecodedFrame:
    index: int
    timestamp_seconds: float | None
    rgb: NDArray[np.uint8]
    pts: int | None
    time_base: Fraction | None


class VideoReader:
    """Index a video and decode individual frames with bounded memory.

    ``progress``, when provided, receives the number of indexed frames and may
    return False to cancel. The caller should run construction off the UI thread
    for long files. The reader is intended for access from one thread at a time.
    """

    def __init__(self, path: str | Path, progress: Callable[[int], bool | None] | None = None,
                 cache_size: int = 12) -> None:
        self.path = str(Path(path).expanduser().resolve())
        self._cache_size = max(1, cache_size)
        self._cache: OrderedDict[int, DecodedFrame] = OrderedDict()
        self._index: list[tuple[int | None, Fraction | None]] = []
        self._container = av.open(self.path)
        self._stream = next(iter(self._container.streams.video), None)
        if self._stream is None:
            self._container.close()
            raise ValueError("The file has no video stream")
        stream = self._stream
        fps = float(stream.average_rate) if stream.average_rate else None
        duration = (float(stream.duration * stream.time_base)
                    if stream.duration is not None and stream.time_base else None)
        try:
            for frame in self._container.decode(stream):
                self._index.append((frame.pts, frame.time_base))
                if progress is not None and progress(len(self._index)) is False:
                    raise InterruptedError("Video indexing cancelled")
            if not self._index:
                raise ValueError("The video contains no decodable frames")
            self.metadata = VideoMetadata(self.path, stream.codec_context.width,
                                          stream.codec_context.height, fps,
                                          duration, len(self._index))
            self._reset_decoder()
        except BaseException:
            self._container.close()
            raise

    @property
    def frame_count(self) -> int:
        return len(self._index)

    @property
    def timestamps(self) -> list[float | None]:
        """Presentation timestamps in seconds in decoded frame order."""
        return [float(pts * base) if pts is not None and base is not None else None
                for pts, base in self._index]

    def _reset_decoder(self) -> None:
        self._container.close()
        self._container = av.open(self.path)
        self._stream = self._container.streams.video[0]
        self._frames = iter(self._container.decode(self._stream))
        self._next_index = 0

    def get_frame(self, index: int) -> DecodedFrame:
        if not 0 <= index < self.frame_count:
            raise IndexError(f"Frame index {index} outside 0..{self.frame_count - 1}")
        if index in self._cache:
            self._cache.move_to_end(index)
            return self._cache[index]
        if index < self._next_index:
            self._reset_decoder()
        while self._next_index <= index:
            try:
                frame = next(self._frames)
            except StopIteration as exc:
                raise RuntimeError("Video changed or failed to decode after indexing") from exc
            current = self._next_index
            self._next_index += 1
            if current == index:
                pts, base = self._index[current]
                timestamp = float(pts * base) if pts is not None and base is not None else None
                decoded = DecodedFrame(current, timestamp, frame.to_ndarray(format="rgb24"), pts, base)
                self._cache[current] = decoded
                while len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
                return decoded
        raise RuntimeError("Unable to decode requested frame")

    def close(self) -> None:
        self._container.close()
        self._cache.clear()

    def __enter__(self) -> VideoReader:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
