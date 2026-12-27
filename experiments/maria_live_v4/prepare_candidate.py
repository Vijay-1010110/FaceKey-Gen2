"""Prepare a Maria-specific jaw-range experiment without altering v3.

This candidate increases the maximum displacement of the lower mouth.  It is
an artistic retargeting experiment, not a measurement of anatomical motion.
Compare rendered controls with the v3 baseline before treating it as an
improvement.
"""
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "maria_facial_rig" / "build.py"
text = source.read_text(encoding="utf-8")
replacements = {
    "-.0075*lower*front*side": "-.0125*lower*front*side",
    "(1,-.0073*falloff)": "(1,-.0123*falloff)",
}
for old, new in replacements.items():
    if text.count(old) != 1:
        raise ValueError(f"Unexpected source generator; expected one occurrence of {old!r}")
    text = text.replace(old, new)
(Path(__file__).parent / "build_candidate.py").write_text(text, encoding="utf-8")
