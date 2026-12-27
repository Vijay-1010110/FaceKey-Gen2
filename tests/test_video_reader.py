from fractions import Fraction

import av
import numpy as np
import pytest

from facekey.video import VideoReader


@pytest.fixture
def variable_rate_video(tmp_path):
    path = tmp_path / "variable.mkv"
    with av.open(str(path), mode="w") as output:
        stream = output.add_stream("ffv1", rate=10)
        stream.width = 32
        stream.height = 24
        stream.pix_fmt = "bgr0"
        stream.time_base = Fraction(1, 1000)
        for pts, value in [(0, 10), (100, 70), (400, 140), (550, 220)]:
            image = np.full((24, 32, 3), value, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(image, format="rgb24")
            frame.pts = pts
            frame.time_base = Fraction(1, 1000)
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return path


def test_preserves_variable_timestamps_and_exact_navigation(variable_rate_video):
    with VideoReader(variable_rate_video, cache_size=1) as reader:
        assert reader.frame_count == 4
        assert reader.timestamps == pytest.approx([0, 0.1, 0.4, 0.6])
        for index, pixel in [(0, 10), (3, 220), (1, 70), (2, 140), (0, 10)]:
            frame = reader.get_frame(index)
            assert frame.index == index
            assert frame.timestamp_seconds == pytest.approx(reader.timestamps[index])
            assert frame.rgb[0, 0, 0] == pixel
        with pytest.raises(IndexError):
            reader.get_frame(4)


def test_indexing_can_be_cancelled(variable_rate_video):
    with pytest.raises(InterruptedError):
        VideoReader(variable_rate_video, progress=lambda count: count < 2)


def test_qt_decoder_returns_latest_requested_frame(variable_rate_video):
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
    from facekey.visualization.decoder import DecoderWorker

    app = QCoreApplication.instance() or QCoreApplication([])
    loop = QEventLoop()
    worker = DecoderWorker(str(variable_rate_video))
    received = []
    errors = []
    request_ids = []

    def on_ready(metadata, timestamps):
        assert metadata.frame_count == len(timestamps) == 4
        for index in (3, 1, 2):
            request_ids.append(worker.request_frame(index))

    def on_frame(request_id, frame):
        received.append((request_id, frame))
        if request_ids and request_id == request_ids[-1]:
            loop.quit()

    def on_error(message):
        errors.append(message)
        loop.quit()

    worker.ready.connect(on_ready)
    worker.frame_ready.connect(on_frame)
    worker.failed.connect(on_error)
    QTimer.singleShot(10000, loop.quit)
    worker.start()
    try:
        loop.exec()
    finally:
        worker.stop()
        assert worker.wait(5000)
    assert not errors
    assert received and received[-1][0] == request_ids[-1]
    assert received[-1][1].index == 2
    assert received[-1][1].rgb[0, 0, 0] == 140
    assert app is not None
