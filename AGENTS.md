# FaceKey AI project guidance

FaceKey AI is a local-first research project for extracting time-aligned, engine-independent facial measurements from video and, eventually, predicting animation controls from audio. The immediate milestone is the Facial Measurement Laboratory. Do not start model training or imply that a facial animation model or validated dataset already exists.

## Research principles

- Treat landmarks and blendshapes as approximate model outputs, not ground truth. Separate measured image-space quantities, proxies, estimates and missing values; never fabricate labels for hidden anatomy.
- Keep jaw/chin movement distinct from inner-lip separation. A chin landmark is a proxy, not a direct measurement of jaw rotation. Frontal projections cannot establish depth or anatomical lip thickness.
- Document coordinate systems, units, normalization, topology, timestamp origin and assumptions. Preserve raw measurements when adding derived ones. Pose/scale compensation and calibration do not remove all perspective or identity effects.
- Test hypotheses experimentally; do not claim that an acoustic feature uniquely determines an articulatory configuration. Validate accuracy and generalization on held-out recordings and, where possible, speakers.
- Preserve actual presentation timestamps, including variable-frame-rate timing, and represent missing, duplicate, invalid or unreliable data explicitly. Do not infer a timestamp merely from frame index and nominal FPS.

## Engineering

- Keep mathematical code independent from the UI and cover geometry and timing with focused tests. Keep the interface responsive, make long operations cancellable, and avoid retaining all decoded video frames in RAM.
- Preserve source recordings, avoid unnecessary copying, and do not upload personal video or audio by default. External model acquisition must be explicit.
- Maintain modular, readable Python with type annotations where helpful. Prefer small, verifiable increments to speculative abstractions. No hardcoded personal filesystem paths.
- Keep documentation honest about implementation, tests and limitations. Record decisions and sources when algorithms, landmark indices, dependencies or licenses change.
- The target machine has Windows 11, 8 GB RAM and a 4 GB GTX 1650 Mobile; CPU usability and measured resource use matter. GPU acceleration, sub-million-parameter models and real-time performance are goals, not established results.

## Assistant interaction with the lab

- Prefer the lab's programmatic CLI and MCP controls for inspecting state, setting controls, capturing renders, and testing results. The desktop GUI is for the user; do not operate it through desktop UI automation unless the user explicitly asks.
- Start the controllable inspector with `run_expression_inspector.bat`; its default local endpoint is `facekey-lab`. On Windows, `facekey_control.bat` provides the CLI without environment setup. See `docs/inspector_control.md` for commands, render captures, and MCP setup. Do not assume the newly created MCP server is already registered in the active host.
- In a restricted Windows sandbox, local named-pipe access can be denied. Use an appropriately authorized command invocation when necessary; do not fall back to desktop UI automation.
