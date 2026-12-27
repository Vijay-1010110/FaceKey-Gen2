"""Artistic expressions for manually posing a character.

These presets describe visual morph weights, not measurements of emotion or
ground-truth expressions. Target names follow the bundled avatar; a different
model may support only a subset. Custom presets can use any model morph name.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import tempfile
from typing import Mapping


# Use independent left/right targets instead of overlapping global targets.
# Values are deliberately restrained to leave room for users to adjust them.
BUILTIN_PRESETS: dict[str, dict[str, float]] = {
    "Neutral": {},
    "Gentle smile": {"mouthSmileLeft": 0.38, "mouthSmileRight": 0.38},
    "Happy": {"mouthSmileLeft": 0.68, "mouthSmileRight": 0.68,
              "cheekSquintLeft": 0.12, "cheekSquintRight": 0.12},
    "Laugh": {"mouthSmileLeft": 0.65, "mouthSmileRight": 0.65,
              "cheekSquintLeft": 0.15, "cheekSquintRight": 0.15,
              "jawOpen": 0.28},
    "Angry": {"browDownLeft": 0.62, "browDownRight": 0.62,
              "eyeSquintLeft": 0.20, "eyeSquintRight": 0.20,
              "mouthPressLeft": 0.26, "mouthPressRight": 0.26},
    "Sad": {"browInnerUp": 0.48, "mouthFrownLeft": 0.46,
            "mouthFrownRight": 0.46, "eyeBlinkLeft": 0.12, "eyeBlinkRight": 0.12},
    "Surprised": {"browInnerUp": 0.58, "browOuterUpLeft": 0.42,
                  "browOuterUpRight": 0.42, "eyeWideLeft": 0.24,
                  "eyeWideRight": 0.24, "jawOpen": 0.34},
    "Disgusted": {"noseSneerLeft": 0.55, "noseSneerRight": 0.55,
                  "mouthUpperUpLeft": 0.22, "mouthUpperUpRight": 0.22,
                  "browDownLeft": 0.18, "browDownRight": 0.18},
    "Worried": {"browInnerUp": 0.55, "browOuterUpLeft": 0.18,
                "browOuterUpRight": 0.18, "mouthFrownLeft": 0.24,
                "mouthFrownRight": 0.24},
    "Afraid": {"browInnerUp": 0.58, "browOuterUpLeft": 0.30,
               "browOuterUpRight": 0.30, "eyeWideLeft": 0.22,
               "eyeWideRight": 0.22, "mouthStretchLeft": 0.22,
               "mouthStretchRight": 0.22, "jawOpen": 0.13},
    "Sleepy": {"eyeBlinkLeft": 0.44, "eyeBlinkRight": 0.44,
               "browOuterUpLeft": 0.08, "browOuterUpRight": 0.08},
    "Kiss": {"mouthPucker": 0.66},
    "Blink": {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0},
    "Wink left": {"eyeBlinkLeft": 1.0},
    "Wink right": {"eyeBlinkRight": 1.0},
}


def _name(value: object, kind: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError(f"Invalid {kind} name")
    return value


def _weight(value: object, kind: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {kind}")
    try:
        result = float(value)
    except (OverflowError, ValueError) as error:
        raise ValueError(f"Invalid {kind}") from error
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError(f"{kind.capitalize()} must be finite and between 0 and 1")
    return result


def validate_preset(preset: Mapping[str, object]) -> dict[str, float]:
    """Copy and validate a mapping of morph names to weights in [0, 1]."""
    if not isinstance(preset, Mapping) or len(preset) > 512:
        raise ValueError("Preset must be a mapping of at most 512 controls")
    return {_name(key, "control"): _weight(value, "weight") for key, value in preset.items()}


def preset_weights(preset: Mapping[str, object], intensity: float) -> dict[str, float]:
    """Scale a preset's weights by an explicit visual intensity in [0, 1].

    Returned keys are only those contained in the preset. The caller decides
    whether to replace or layer other model controls, and must explicitly set
    unrelated controls to zero when replacing a complete pose.
    """
    scale = _weight(intensity, "intensity")
    return {name: value * scale for name, value in validate_preset(preset).items()}


def _validate_collection(presets: object) -> dict[str, dict[str, float]]:
    if not isinstance(presets, Mapping) or len(presets) > 200:
        raise ValueError("Presets must be a mapping of at most 200 named poses")
    return {_name(name, "preset"): validate_preset(weights) for name, weights in presets.items()}


def load_custom_presets(path: str | Path) -> dict[str, dict[str, float]]:
    """Read a versioned JSON collection, rejecting malformed weights."""
    with Path(path).open(encoding="utf-8") as source:
        document = json.load(source)
    if not isinstance(document, dict) or type(document.get("version")) is not int or document["version"] != 1:
        raise ValueError("Unsupported or missing preset file version")
    return _validate_collection(document.get("presets"))


def save_custom_presets(path: str | Path, presets: Mapping[str, Mapping[str, float]]) -> None:
    """Atomically write a validated collection to the specified local path.

    The destination is replaced if it already exists; callers should confirm
    overwrites in the UI before invoking this function.
    """
    destination = Path(path)
    clean = _validate_collection(presets)
    serialized = json.dumps({"version": 1, "presets": clean}, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                                         prefix=".facekey-presets-", suffix=".tmp", delete=False) as out:
            temporary = out.name
            out.write(serialized)
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
