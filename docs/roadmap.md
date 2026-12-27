# Roadmap

This project begins at the research and implementation stage; no dataset, trained model, validated measurement accuracy or performance benchmark is assumed.

1. **Facial measurement laboratory:** local video inspection, actual presentation timestamps, landmark overlays for four lip boundaries and chin/references, geometry, neutral calibration, annotation, plots and export. Verify topology, failure handling, frame synchronization and reproducibility on controlled recordings. Document gaps in the current implementation before using its outputs for research.
2. **Acoustic analysis:** extract synchronized audio, inspect waveform and spectral features, retain validity for unreliable pitch and formants, and study correlations and lags rather than assume one-to-one mappings.
3. **Baselines and models:** only after reliable measurement and data collection, compare simple regression and small temporal models with causal and limited-lookahead contexts. Split by session and speaker, and measure inference latency, size, memory and held-out accuracy.
4. **Procedural integration:** investigate blink, gaze, expressions and character-specific animation independently from ambiguous acoustic cues. Export versioned engine-independent controls for external renderers.

The proposed exact-sync audio-to-rig pipeline and its open questions are in
[audio-to-rig design](audio_to_rig_design.md). Its standalone rational clock
is implemented and tested; ingest, feature extraction, training and runtime
remain future work. Preserve original variable-frame-rate timestamps even when
constructing a derived CFR master.

Targets such as CPU real-time inference, 30/60 FPS output, fewer than one million parameters, quantization and streaming are experimental goals to benchmark rather than established capabilities. The initial system should not reconstruct hidden anatomy or train a neural network.
