# Audio-to-rig pipeline: design and unresolved decisions

This document records the proposed future pipeline. Only the rational clock in
`facekey.dataset.clock` is implemented; conversion, separation, features,
dataset shards, training, runtime and rig export are not implemented or
validated. The existing facial laboratory remains the first milestone.

## Source timing and derived master

Keep source media unchanged, including decoded presentation timestamps,
time bases, missing PTS and variable-frame-rate timing. A CFR/16 kHz PCM master
is a **derived** artifact, not a replacement for the source timing. Its
manifest must eventually record how each output frame was selected or
interpolated from the source, duplication/drop decisions, stream start times,
audio resampling and trimming/padding, and the mapping between master zero and
original stream timestamps. A/V offsets and decoder edits are not resolved by
choosing CFR. Do not reject a recording merely because it is VFR: assess whether
the mapping is trustworthy and retain its provenance.

For sample count `S`, sample rate `fs` and rational frame rate `F = p/q`,
the clock calculates `N = round((S/fs)*F)`, center time
`t_n = (2n+1)q/(2p)`, and `s_n = round(t_n*fs)` using exact rational
arithmetic and round-to-nearest, ties-to-even. It accepts any positive integer
sample rate, with 16 kHz the default. It does not modify, trim, pad or resample
audio. The exact duration mismatch is available for auditing.

Rounding guarantees `abs(S/fs - N/F) <= 0.5/F`, **not** strict `<` in
the exact half-frame case. Rounding policy cannot make the strict inequality
true there. `strict_duration_invariant` reports failure and leaves any
trim/pad/reject choice to the eventual ingestion layer. Very short clips can
produce zero frames, or a final rounded sample index equal to `S`: the clock
reports an out-of-range center rather than clamping it. Audio windows can cross
either endpoint; downstream processing must explicitly choose and record
padding or invalidate those frames. A 400-sample even window `[s_n-200,
s_n+200)` uses `s_n` as its right-hand middle sample, so the window's
geometric center is half a sample earlier. Feature timestamps must document
this convention and actual padding.

The clock's iterator uses O(1) extra memory, O(1) arithmetic per frame and
does not accumulate floating-point rounding drift. Synthetic 120-second tests
check exact frame/sample arithmetic for 24, 30, 60 and 30000/1001 fps; they do
not demonstrate actual decoded A/V synchronization or plosive closure accuracy.

## Prospective paired data contract

After real acquisition and validation, a versioned segment manifest should
identify the recording and source-to-master mapping, rational FPS, sample rate,
sample and frame counts, audio provenance, crop transforms, model versions,
canonical ordered channel names and units, and annotation provenance. Proposed
arrays are `log_mel[N,64]`, `log_rms[N]`, `vad_gate[N]`, `sfx_impulse[N]`,
`y_target[N,D]`, `valid_mask[N]`, and `sample_idx[N]`. `sample_idx` is signed
int64 when serialized; verify representable range before conversion. Missing
targets must not become zero targets. A single frame mask may be insufficient:
occlusion or uncertainty can affect only some channels, and an audio feature
window can be invalid independently of a visual target. Design distinct masks
and handle these cases before freezing a training shard format. Explicitly name
the rig controls and mapping before claiming that all are bounded in [0,1];
some character rigs use signed or non-normalized parameters.

## Research cautions before implementation

- Source separation can alter speech cues and timing. Retain the original mix,
  identify the separator and test delay and failure modes; do not treat the
  isolated vocal as ground truth.
- Audio onsets and mouth-opening derivatives do not reliably coincide:
  anticipation, bilabial closure and release, weak mouth movement, music and
  noise can bias cross-correlation. Estimate confidence on suitable events,
  inspect per-shot offsets, validate against manually labeled synchronization
  events and allow an unknown result. A forced-alignment phoneme is a timing
  cue, not proof that the lips are visibly closed in a particular frame.
- A rigid-pose transform does not by itself uniquely recover expression or jaw
  motion. ROI smoothing, crop truncation, pose fitting, occlusions, tracker
  errors, and 3DMM-to-rig mapping all require calibration and visual review.
  Do not fabricate hidden tongue labels.
- Whole-utterance amplitude normalization can obscure absolute level, but raw
  RMS also depends on microphone gain and distance; it is not a direct measure
  of vocal effort or emotion. VAD can miss nonverbal sounds and whispered
  speech. Spectral flux can respond to speech, music and noise, not just SFX.
- A bidirectional offline model cannot simply be switched into a causal runtime
  model: architecture, training and evaluation must explicitly support each
  mode. DSP timing, lookahead, filter delay and underruns all contribute to
  latency. Hardware and quantization performance must be benchmarked.
- Position losses require valid targets per channel. Velocity requires both
  adjacent samples valid; acceleration requires all three; neither may cross
  a shot, missing-data gap or segment boundary. Their scaling must account for
  time steps when comparing different frame rates. Dataset splits must isolate
  recording sessions and speakers as available.
- A one-sample click can test the alignment of deterministic feature extraction
  only after window shape, sample-to-frame convention and edge padding are
  defined. It does not imply that a trained model or smoothed output has its
  peak on that sample or frame. Lip closure often *precedes* acoustic release;
  a fixed ±1-frame closure-to-transient gate is not a universal ground truth.
  Validate event-specific offsets against reviewed labels and report errors and
  coverage. Gate silence/SFX behavior only after defining expected controls,
  edge cases and the actual implemented model/runtime.
