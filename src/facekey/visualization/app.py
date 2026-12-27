"""A local, inspectable first version of the Facial Measurement Laboratory."""
from __future__ import annotations

import sys
import hashlib
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QSlider, QSpinBox, QSplitter, QTextEdit, QVBoxLayout, QWidget)

from facekey.calibration.neutral import NeutralCalibration
from facekey.dataset.session import ANNOTATIONS, STATES, Session
from facekey.geometry.measurements import measure_landmarks
from facekey.tracking.detector import FaceDetector
from facekey.tracking.topology import CONTOURS, REFERENCE_POINTS
from facekey.video import VideoReader
from facekey.visualization.decoder import DecoderWorker

COLORS = {"upper_outer_lip": "#49df84", "upper_inner_lip": "#ffe05a",
          "lower_inner_lip": "#ff74b8", "lower_outer_lip": "#64adff",
          "jaw": "#c78aff", "reference_points": "#ffffff", "all_landmarks": "#b9bec7"}
PLOT_KEYS = ("chin_y", "mouth_opening_center", "upper_lip_height", "lower_lip_height", "mouth_width")


class AnalysisWorker(QThread):
    result = Signal(int, object)
    progress = Signal(int)
    failed = Signal(str)

    def __init__(self, path: str, model: str):
        super().__init__(); self.path = path; self.model = model

    def run(self):
        try:
            with VideoReader(self.path, progress=lambda n: not self.isInterruptionRequested()) as reader, FaceDetector(self.model) as detector:
                for i in range(reader.frame_count):
                    if self.isInterruptionRequested(): break
                    frame = reader.get_frame(i)
                    found = detector.detect(frame.rgb)
                    m = measure_landmarks(found.landmarks if found else None, reader.metadata.width, reader.metadata.height)
                    record = {"timestamp_seconds": frame.timestamp_seconds, "pts": frame.pts,
                              "time_base_numerator": frame.time_base.numerator if frame.time_base else None,
                              "time_base_denominator": frame.time_base.denominator if frame.time_base else None,
                              "tracking_valid": m.tracking_valid,
                              "raw": m.raw, "normalized": m.normalized, "roll_degrees": m.roll_degrees,
                              "landmarks": found.landmarks.tolist() if found else None,
                              "blendshapes": found.blendshapes if found else {}}
                    self.result.emit(i, record)
                    self.progress.emit(i + 1)
        except InterruptedError:
            pass
        except Exception as exc:
            self.failed.emit(str(exc))


class VideoView(QWidget):
    def __init__(self, mouth=False):
        super().__init__(); self.rgb = None; self.points = None; self.mouth = mouth
        self.enabled = set(COLORS) - {"all_landmarks"}; self.zoom = 1.0; self.pan = QPointF(); self.drag = None
        self.setMinimumSize(280, 160)

    def set_frame(self, rgb, points):
        self.rgb = rgb; self.points = np.asarray(points) if points is not None else None; self.update()

    def wheelEvent(self, event):
        self.zoom = min(8.0, max(1.0, self.zoom * (1.2 if event.angleDelta().y() > 0 else 1/1.2))); self.update()

    def mousePressEvent(self, event): self.drag = event.position()
    def mouseReleaseEvent(self, event): self.drag = None
    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += event.position() - self.drag; self.drag = event.position(); self.update()

    def paintEvent(self, event):
        p = QPainter(self); p.fillRect(self.rect(), QColor("#15191e"))
        if self.rgb is None:
            p.setPen(Qt.GlobalColor.white); p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Open a video to begin"); return
        h, w = self.rgb.shape[:2]
        img = QImage(self.rgb.data, w, h, self.rgb.strides[0], QImage.Format.Format_RGB888)
        # The close-up uses a fixed face-relative region only when landmarks exist.
        source = QRectF(0, 0, w, h)
        if self.mouth and self.points is not None and len(self.points) > 291:
            pts = self.points[list(CONTOURS["lower_outer_lip"]) + list(CONTOURS["upper_outer_lip"]), :2] * [w, h]
            lo, hi = pts.min(axis=0), pts.max(axis=0); center = (lo + hi) / 2
            side = max((hi[0] - lo[0]) * 1.8, (hi[1] - lo[1]) * 3, 20)
            source = QRectF(float(center[0]-side/2), float(center[1]-side/2), float(side), float(side))
        scale = min(self.width()/source.width(), self.height()/source.height()) * self.zoom
        target = QRectF((self.width()-source.width()*scale)/2+self.pan.x(), (self.height()-source.height()*scale)/2+self.pan.y(), source.width()*scale, source.height()*scale)
        p.drawImage(target, img, source)
        if self.points is None: return
        def pt(i):
            x, y = self.points[i, :2] * [w, h]
            return QPointF(target.left() + (x-source.left())*scale, target.top() + (y-source.top())*scale)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if "all_landmarks" in self.enabled:
            p.setPen(QPen(QColor(COLORS["all_landmarks"]), 2))
            for i in range(len(self.points)): p.drawPoint(pt(i))
        for name, indices in CONTOURS.items():
            if name in self.enabled and max(indices) < len(self.points):
                p.setPen(QPen(QColor(COLORS[name]), 2)); p.drawPolyline(QPolygonF([pt(i) for i in indices]))
        if "reference_points" in self.enabled:
            p.setPen(QPen(QColor("white"), 5))
            for i in REFERENCE_POINTS:
                if i < len(self.points): p.drawPoint(pt(i))


class Graph(QWidget):
    selected = Signal(int)
    def __init__(self):
        super().__init__(); self.session = None; self.current = 0; self.timestamps = []; self.setMinimumHeight(145)
    def axis(self):
        available = [(i, t) for i, t in enumerate(self.timestamps) if t is not None]
        if len(available) > 1 and all(a[1] <= b[1] for a, b in zip(available, available[1:])) and available[-1][1] > available[0][1]:
            return dict(available), available[0][1], available[-1][1]
        return {i: float(i) for i in range(len(self.timestamps))}, 0.0, float(max(1, len(self.timestamps)-1))
    def mousePressEvent(self, event):
        positions, lo, hi = self.axis()
        if positions:
            target = lo + (hi-lo)*max(0, min(1, event.position().x()/max(1, self.width())))
            self.selected.emit(min(positions, key=lambda i: abs(positions[i]-target)))
    def paintEvent(self, event):
        p = QPainter(self); p.fillRect(self.rect(), QColor("#181d23")); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.session or not self.session.frames:
            p.setPen(QColor("#bec8d3")); p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Analyze video to view normalized measurements"); return
        frames = self.session.frames; positions, xlo, xhi = self.axis(); xspan = max(xhi-xlo, 1e-9)
        # Each series is scaled independently; this graph compares timing, not magnitude.
        for n, key in enumerate(PLOT_KEYS):
            values = [(i, f.get("normalized", {}).get(key)) for i, f in sorted(frames.items())]
            vals = [v for _, v in values if v is not None]
            if not vals: continue
            lo, hi = min(vals), max(vals); span = max(hi-lo, 1e-9); color = QColor(list(COLORS.values())[n]); p.setPen(QPen(color, 1.5))
            last = None; last_index = None
            for i, v in values:
                if v is None or i not in positions: last = None; last_index = None; continue
                point = QPointF((positions[i]-xlo)/xspan*self.width(), self.height()-18-(v-lo)/span*(self.height()-38))
                if last is not None and i == last_index + 1: p.drawLine(last, point)
                last = point; last_index = i
            p.drawText(8+n*150, 15, key)
        if self.current in positions:
            p.setPen(QPen(QColor("#ffffff"), 1)); x = (positions[self.current]-xlo)/xspan*self.width(); p.drawLine(QPointF(x, 20), QPointF(x, self.height()))


class Lab(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle("FaceKey AI · Facial Measurement Laboratory"); self.resize(1400, 900)
        self.meta = None; self.session = None; self.index = 0; self.worker = None; self.decoder = None; self.calibration = None
        self.loading = False; self.playing = False; self.latest_request = 0; self.last_frame = None
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.timeout.connect(self.advance)
        central = QWidget(); self.setCentralWidget(central); root = QVBoxLayout(central)
        bar = QHBoxLayout(); root.addLayout(bar)
        for title, slot in [("Open video", self.open_video), ("Open session", self.open_session), ("Save session", self.save_session), ("Export…", self.export), ("Analyze…", self.analyze), ("Cancel", self.cancel)]:
            b = QPushButton(title); b.clicked.connect(slot); bar.addWidget(b)
        self.progress = QProgressBar(); self.progress.setFormat("Ready"); bar.addWidget(self.progress, 1)
        splitter = QSplitter(); root.addWidget(splitter, 1)
        left = QWidget(); ll = QVBoxLayout(left); self.view = VideoView(); ll.addWidget(self.view, 1)
        controls = QHBoxLayout(); ll.addLayout(controls)
        for title, slot in [("◀ frame", lambda: self.seek(self.index-1)), ("Play / Pause", self.toggle_play), ("frame ▶", lambda: self.seek(self.index+1))]:
            b = QPushButton(title); b.clicked.connect(slot); controls.addWidget(b)
        self.speed = QComboBox(); self.speed.addItems(["0.25", "0.5", "1", "1.5", "2"]); self.speed.setCurrentText("1"); controls.addWidget(QLabel("Speed")); controls.addWidget(self.speed)
        self.timeline = QSlider(Qt.Orientation.Horizontal); self.timeline.valueChanged.connect(self.seek); ll.addWidget(self.timeline)
        self.info = QLabel("No video loaded"); ll.addWidget(self.info)
        self.graph = Graph(); self.graph.selected.connect(self.seek); ll.addWidget(self.graph)
        ll.addWidget(QLabel("Graph: each series has its own vertical scale; click to seek. Missing PTS is skipped."))
        splitter.addWidget(left)
        side = QWidget(); sl = QVBoxLayout(side); self.mouth = VideoView(True); sl.addWidget(self.mouth)
        sl.addWidget(QLabel("Overlays · mouse wheel zooms; drag pans"))
        overlay_row = QHBoxLayout(); sl.addLayout(overlay_row)
        overlay_col = QVBoxLayout(); overlay_row.addLayout(overlay_col)
        for name, color in COLORS.items():
            cb = QCheckBox(name.replace("_", " ")); cb.setStyleSheet(f"color: {color}"); cb.setChecked(name != "all_landmarks")
            cb.toggled.connect(lambda checked, n=name: self.overlay(n, checked)); overlay_col.addWidget(cb)
        self.measurements = QTextEdit(); self.measurements.setReadOnly(True); overlay_row.addWidget(self.measurements, 1)
        bounds = QHBoxLayout(); sl.addLayout(bounds); self.start = QSpinBox(); self.end = QSpinBox()
        bounds.addWidget(QLabel("Frame range")); bounds.addWidget(self.start); bounds.addWidget(self.end)
        for title, slot in [("Start = current", lambda: self.start.setValue(self.index)), ("End = current", lambda: self.end.setValue(self.index)), ("Calibrate range", self.calibrate), ("Reset", self.reset_calibration)]:
            b = QPushButton(title); b.clicked.connect(slot); bounds.addWidget(b)
        form = QFormLayout(); sl.addLayout(form); self.annotation = QComboBox(); self.annotation.addItems(ANNOTATIONS); self.state = QComboBox(); self.state.addItems(STATES)
        form.addRow("Annotation", self.annotation); form.addRow("State", self.state)
        self.annotation.currentTextChanged.connect(self.show_annotation)
        row = QHBoxLayout(); sl.addLayout(row)
        for title, slot in [("Apply to current", lambda: self.annotate(False)), ("Apply to range", lambda: self.annotate(True))]:
            b = QPushButton(title); b.clicked.connect(slot); row.addWidget(b)
        splitter.addWidget(side); splitter.setSizes([850, 550]); self.statusBar().showMessage("Open a video; choose a local Face Landmarker model when analyzing.")

    def error(self, text): QMessageBox.warning(self, "FaceKey", str(text))
    def busy(self): return bool((self.worker and self.worker.isRunning()) or self.loading)
    def open_video(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open video", "", "Video files (*.mp4 *.mov *.mkv *.avi *.webm);;All files (*)")
        if path: self.begin_open(path, None)
    def begin_open(self, path, session):
        if self.busy(): self.error("Wait for the current task or cancel it first."); return
        self.timer.stop(); self.playing = False
        if self.decoder: self.decoder.stop(); self.decoder.wait()
        self.meta = None; self.pending_session = session; self.progress.setRange(0, 0); self.loading = True; self.decoder = DecoderWorker(path)
        self.decoder.progress.connect(lambda n: self.statusBar().showMessage(f"Indexing decoded frames: {n}"))
        self.decoder.ready.connect(self.opened); self.decoder.frame_ready.connect(self.frame_ready); self.decoder.failed.connect(self.task_failed); self.decoder.finished.connect(self.decoder_finished); self.decoder.start()
    def opened(self, meta, timestamps):
        self.loading = False; self.task_finished(); self.meta = meta; self.session = self.pending_session or Session(meta.path); self.calibration = NeutralCalibration.from_dict(self.session.calibration) if self.session.calibration else None
        self.timeline.setRange(0, meta.frame_count-1); self.start.setMaximum(meta.frame_count-1); self.end.setMaximum(meta.frame_count-1); self.start.setValue(0); self.end.setValue(0)
        self.timestamps = timestamps; self.graph.timestamps = timestamps; self.graph.session = self.session; self.seek(0)
        self.statusBar().showMessage("Video indexed. Select Analyze to extract landmarks.")
    def decoder_finished(self):
        if self.loading: self.loading = False; self.task_finished()
    def task_failed(self, message): self.error(message)
    def task_finished(self): self.progress.setRange(0, 100); self.progress.setValue(0); self.progress.setFormat("Ready")
    def open_session(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open session", "", "FaceKey session (*.json)")
        if path:
            try:
                session = Session.load(path)
                if not Path(session.video_path).is_file():
                    self.error("Original video was not found. Select its current location.")
                    video, _ = QFileDialog.getOpenFileName(self, "Locate original video")
                    if not video: return
                    session.video_path = video
                self.begin_open(session.video_path, session)
            except Exception as exc: self.error(exc)
    def save_session(self):
        if not self.session: return
        path, _ = QFileDialog.getSaveFileName(self, "Save session", "", "FaceKey session (*.facekey.json)")
        if path:
            try: self.session.save(path)
            except Exception as exc: self.error(exc)
    def export(self):
        if not self.session: return
        path = QFileDialog.getExistingDirectory(self, "Export to folder")
        if path:
            try: self.session.export(path); self.statusBar().showMessage(f"Exported to {path}")
            except Exception as exc: self.error(exc)
    def analyze(self):
        if not self.meta or self.busy(): return
        model, _ = QFileDialog.getOpenFileName(self, "Select MediaPipe Face Landmarker model", str(Path("assets").resolve()), "Model (*.task)")
        if not model: return
        if self.session.frames:
            answer = QMessageBox.question(self, "Replace analysis?", "Starting a new analysis replaces existing measurements and calibration, including if you cancel. Save the session first if you need to keep them. Continue?")
            if answer != QMessageBox.StandardButton.Yes: return
        try:
            with open(model, "rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            import mediapipe
            self.session.analysis = {"model_name": Path(model).name, "model_sha256": digest, "mediapipe_version": mediapipe.__version__, "mode": "IMAGE"}
        except Exception as exc: self.error(exc); return
        self.session.frames.clear(); self.session.calibration = None; self.calibration = None; self.graph.update()
        self.worker = AnalysisWorker(self.meta.path, model); self.progress.setRange(0, self.meta.frame_count); self.progress.setFormat("Analyzing %v / %m")
        self.worker.result.connect(self.record); self.worker.progress.connect(self.progress.setValue); self.worker.failed.connect(self.task_failed); self.worker.finished.connect(self.task_finished); self.worker.start()
    def cancel(self):
        if self.worker and self.worker.isRunning(): self.worker.requestInterruption()
        if self.loading and self.decoder: self.decoder.stop()
    def record(self, i, record):
        self.session.frames[i] = record
        if i == self.index and self.last_frame is not None and self.last_frame.index == i: self.render_frame(self.last_frame)
        if i % 30 == 0: self.graph.update()
    def seek(self, index):
        if not self.meta: return
        index = max(0, min(int(index), self.meta.frame_count-1)); self.index = index
        self.timeline.blockSignals(True); self.timeline.setValue(index); self.timeline.blockSignals(False)
        self.latest_request = self.decoder.request_frame(index)
    def frame_ready(self, request_id, frame):
        if request_id != self.latest_request: return
        self.last_frame = frame; self.render_frame(frame)
        if self.playing: self.schedule()
    def render_frame(self, frame):
        index = frame.index
        record = self.session.frames.get(index, {}); points = record.get("landmarks")
        self.view.set_frame(frame.rgb, points); self.mouth.set_frame(frame.rgb, points)
        meta = self.meta; timestamp = "missing PTS" if frame.timestamp_seconds is None else f"{frame.timestamp_seconds:.3f} s"
        fps = f"{meta.nominal_fps:.3f}" if meta.nominal_fps else "unknown"
        self.info.setText(f"Frame {index} / {meta.frame_count-1} · PTS {timestamp} · {meta.width} × {meta.height} · nominal {fps} fps")
        lines = ["Tracking: " + ("valid" if record.get("tracking_valid") else "unavailable / invalid")]
        for key, value in record.get("normalized", {}).items(): lines.append(f"{key}: {value:.4f}")
        if record.get("roll_degrees") is not None: lines.append(f"in-plane roll: {record['roll_degrees']:.2f}°")
        if self.calibration and points is not None:
            m = measure_landmarks(np.asarray(points), meta.width, meta.height)
            delta = self.calibration.delta(m)
            lines.append("\nNeutral-relative (normalized):")
            for key in ("chin_y", "mouth_corner_left_y", "mouth_corner_right_y", "mouth_opening_center", "upper_lip_height", "lower_lip_height"):
                if key in delta: lines.append(f"Δ {key}: {delta[key]:+.4f}")
            lines.append("Chin Δy is a jaw proxy, not jaw rotation.")
        self.measurements.setPlainText("\n".join(lines)); self.graph.current = index; self.graph.update(); self.show_annotation()
    def overlay(self, name, enabled):
        for view in (self.view, self.mouth):
            if enabled: view.enabled.add(name)
            else: view.enabled.discard(name)
            view.update()
    def toggle_play(self):
        if not self.meta: return
        self.playing = not self.playing
        if not self.playing: self.timer.stop()
        elif self.last_frame is not None and self.last_frame.index == self.index: self.schedule()
    def schedule(self):
        if self.index >= self.meta.frame_count-1: self.playing = False; return
        a, b = self.timestamps[self.index:self.index+2]
        interval = (b-a) if a is not None and b is not None and b > a else 1/(self.meta.nominal_fps or 30)
        self.timer.start(max(1, round(interval*1000/float(self.speed.currentText()))))
    def advance(self): self.seek(self.index+1)
    def show_annotation(self):
        if self.session:
            value = self.session.annotations.get(self.index, {}).get(self.annotation.currentText(), "unlabeled"); self.state.setCurrentText(value)
    def annotate(self, use_range):
        if not self.session: return
        start, end = (self.start.value(), self.end.value()) if use_range else (self.index, self.index)
        try: self.session.annotate(start, end, self.annotation.currentText(), self.state.currentText()); self.statusBar().showMessage(f"Annotated frames {start}–{end}")
        except ValueError as exc: self.error(exc)
    def calibrate(self):
        if not self.session: return
        start, end = self.start.value(), self.end.value()
        if end < start: self.error("The range end must be at or after its start."); return
        meta = self.meta; frames = []
        for i in range(start, end+1):
            labels = self.session.annotations.get(i, {})
            if any(labels.get(key) == "yes" for key in ("invalid_frame", "tracking_failure", "occlusion")): continue
            points = self.session.frames.get(i, {}).get("landmarks")
            if points is not None: frames.append(measure_landmarks(np.asarray(points), meta.width, meta.height))
        try:
            self.calibration = NeutralCalibration.from_frames(frames); self.session.calibration = self.calibration.to_dict(); self.session.calibration.update({"start_frame": start, "end_frame": end}); self.seek(self.index)
            self.statusBar().showMessage(f"Calibrated from {len(frames)} tracked frames in selected range")
        except ValueError as exc: self.error(exc)
    def reset_calibration(self):
        self.calibration = None
        if self.session: self.session.calibration = None; self.seek(self.index)
    def closeEvent(self, event):
        self.cancel()
        if self.decoder: self.decoder.stop()
        for worker in (self.worker, self.decoder):
            if worker and worker.isRunning(): worker.wait()
        event.accept()


def main():
    app = QApplication.instance() or QApplication(sys.argv); window = Lab(); window.show(); return app.exec()

if __name__ == "__main__":
    sys.exit(main())
