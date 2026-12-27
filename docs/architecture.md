# Architecture and measurement conventions

The first milestone is a local desktop application, not a trained audio-to-animation system. Its intended data flow is:

```text
Video -> decoded frames + presentation timestamps -> landmarks -> 2D geometry
                                                          |          |
                                                 visual inspection   calibration
                                                                     |
                                                annotations + export / session
```

PyAV exposes FFmpeg decoding and frame timing; PySide6 provides the desktop interface; MediaPipe Face Landmarker supplies approximate landmarks; NumPy supports numeric calculations. Mathematical measurements are separate from UI widgets. Detection and video decoding run on background threads and permit cancellation. Decoded-frame caching is bounded, but the current session retains all analyzed landmarks in memory; chunked storage is needed for long recordings.

## Time

A frame presentation time is computed from its presentation timestamp and time base: `seconds = pts * time_base`. The analyzed-frame export stores PTS and its rational time base as well as seconds. The graph uses PTS where available and monotonic, with a frame-index fallback; playback alone falls back to nominal FPS for missing or non-increasing intervals. Audio/video offset and edited media still need validation. See [PyAV time documentation](https://pyav.org/docs/stable/api/time.html).

## Geometry and limitations

The four contours represent upper outer, upper inner, lower inner and lower outer lip boundaries. Landmark lists must be checked against the [MediaPipe face mesh topology](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py) and their order retained when drawing or computing polygon areas. Model outputs are tracked points, not guaranteed anatomical boundaries. Image coordinates measure a projection: lip heights are visible projected heights, not true tissue thickness; depth, lip rolling, contact, teeth and hidden tongue pose cannot be reliably recovered from a single frontal view.

Distances in pixels can be normalized by an explicit image-space reference, such as interocular distance, to reduce resolution and scale effects. Keep the original pixel values. A zero or missing reference makes the normalized result invalid. Mouth-opening area is a projected polygon area and is sensitive to crossing or occluded points. A chin position relative to upper-face references is an indirect jaw proxy; expressions, pose, perspective and tracking errors can also move it. Do not label that proxy as a measured anatomical rotation. Head pose compensation needs explicit calibration and evaluation before displacement is interpreted as anatomical movement.

Neutral calibration can average valid frames over a user-selected interval. Subtracting a neutral reference yields relative motion in the same units, but cannot itself correct head rotation, perspective or changing scale. Record the neutral interval, reference values, validity and normalization method, so results can be recomputed. A visible or uncertain label should remain separate from any automatic geometric estimate.

## Privacy and provenance

Recordings remain local and are referenced rather than copied. Sessions retain source path, analyzed timestamps, model hash and MediaPipe version, measurements, validity, calibration and annotations. A moved source video can be relinked, but its identity is not verified automatically. Unprocessed and undetected frames are not marked as valid neutral frames, and plots do not interpolate across missing tracking results.

## Dependencies

The Python packages are separate from the Face Landmarker model bundle, which must be obtained explicitly from [Google's Face Landmarker documentation](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker/python). Check the model's own terms before redistribution. Qt for Python offers LGPL/GPL and commercial licensing; consult [Qt's licensing documentation](https://doc.qt.io/qtforpython-6/). FFmpeg licensing depends on the build and enabled components; see [FFmpeg legal considerations](https://ffmpeg.org/legal.html). Review the notices of installed dependencies and binaries before distributing an application.
