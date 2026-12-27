"""Artistic response for the experimental Avaturn GLB, in unit weights."""
from collections.abc import Mapping


def avatar_response(values: Mapping[str, float]) -> dict[str, float]:
    """Transform validated held controls, keeping missing controls absent.

    The source lip control assumes the lab's default full scale (0.30 outer
    eye-corner distances). Constants are visual adjustments for this rig.
    No anatomical jaw rotation is derived from a lip gap.
    """
    result = dict(values)
    if "lipSeparation" in values:
        # The authored jaw and funnel already separate the lip surfaces.
        gap = values["lipSeparation"]
        overlap = .90 * values.get("jawOpen", 0) + .34 * values.get("mouthFunnel", 0)
        result["lipSeparation"] = max(0., gap - overlap)

    for side in ("Left", "Right"):
        upper = "mouthUpperUp" + side
        if upper in values:
            result[upper] *= .63
        blink = "eyeBlink" + side
        if blink in values:
            # Keep a wink unilateral. Downward gaze also lowers the lids on
            # this mesh and can intersect the lashes during a strong blink.
            score = values[blink]
            closure = min(1., max(0., (score - .10) / .50))
            result[blink] = closure
            down = "eyeLookDown" + side
            if down in values:
                result[down] *= 1 - closure
        squint = "eyeSquint" + side
        if squint in values:
            result[squint] *= .65
        outer, lower = "browOuterUp" + side, "browDown" + side
        if outer in values:
            result[outer] *= .65
        if lower in values:
            result[lower] = min(1., 1.4 * values[lower])
    return result
