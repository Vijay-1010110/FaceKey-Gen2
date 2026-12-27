"""Single-owner asynchronous video indexing and navigation for the Qt UI."""
from __future__ import annotations

from threading import Condition

from PySide6.QtCore import QThread, Signal

from facekey.video import VideoReader


class DecoderWorker(QThread):
    """Own a VideoReader on this thread and coalesce pending seek requests.

    ``ready`` emits (metadata, timestamps), ``frame_ready`` emits
    (request_id, frame), and ``progress`` emits an indexed frame count. A new
    request replaces any pending request. An already-running decode cannot be
    interrupted; its result is discarded if it becomes obsolete. Receivers
    should also compare request IDs because Qt can already have queued a signal
    when a newer request is submitted.
    """

    ready = Signal(object, object)
    frame_ready = Signal(int, object)
    progress = Signal(int)
    failed = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self._condition = Condition()
        self._stopping = False
        self._pending: tuple[int, int] | None = None
        self._request_id = 0

    def request_frame(self, index: int) -> int:
        """Queue the latest frame index and return its increasing request ID."""
        with self._condition:
            if self._stopping:
                raise RuntimeError("Decoder has been stopped")
            self._request_id += 1
            self._pending = (self._request_id, int(index))
            self._condition.notify()
            return self._request_id

    def stop(self) -> None:
        """Cancel indexing or stop after any currently running decode."""
        with self._condition:
            self._stopping = True
            self._pending = None
            self._condition.notify_all()
        self.requestInterruption()

    def _index_progress(self, count: int) -> bool:
        if count % 30 == 0:
            self.progress.emit(count)
        with self._condition:
            return not self._stopping

    def run(self) -> None:
        try:
            with self._condition:
                if self._stopping:
                    return
            with VideoReader(self.path, progress=self._index_progress) as reader:
                with self._condition:
                    if self._stopping:
                        return
                self.ready.emit(reader.metadata, reader.timestamps)
                while True:
                    with self._condition:
                        self._condition.wait_for(lambda: self._stopping or self._pending is not None)
                        if self._stopping:
                            return
                        request_id, index = self._pending
                        self._pending = None
                    try:
                        frame = reader.get_frame(index)
                    except Exception as exc:
                        with self._condition:
                            relevant = not self._stopping and request_id == self._request_id
                        if relevant:
                            self.failed.emit(str(exc))
                        continue
                    with self._condition:
                        relevant = not self._stopping and request_id == self._request_id
                    if relevant:
                        self.frame_ready.emit(request_id, frame)
        except InterruptedError:
            # Index cancellation is a normal user action.
            if not self._stopping:
                self.failed.emit("Video indexing interrupted")
        except Exception as exc:
            if not self._stopping:
                self.failed.emit(str(exc))
