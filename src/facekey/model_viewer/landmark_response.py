"""Display-only retargeting for the experimental Avaturn rig."""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

import numpy as np

from facekey.model_viewer.response import avatar_response
from facekey.tracking.topology import EXPRESSION_POINTS


@dataclass(frozen=True)
class Cues:
    chin: float
    width: float
    corners: tuple[float, float]
    inner: tuple[float, float]
    outer: tuple[float, float]
    lids: tuple[float, float]
    gap: float
    span_pixels: float


def read_cues(row: dict[str, Any]) -> Cues | None:
    """Camera coordinates in eye-span units, de-rotated by estimated pose.

    Keep the observed projected center lip gap separate. Depth is a model
    estimate used only in orientation compensation, never real distance.
    """
    image = row.get("image_measurements")
    if not isinstance(image, dict) or not row.get("valid"):
        return None
    width, height, gap = (image.get(k) for k in ("image_width_pixels", "image_height_pixels",
                                                "mouth_opening_center_interocular"))
    if not all(type(v) in (int, float) and np.isfinite(v) for v in (width, height, gap)):
        return None
    if min(width, height) < 1 or not 0 <= gap <= .65:
        return None
    try:
        # The two optional iris slots are unused.
        xyz = np.array(row["landmarks_xyz"][:-2], dtype=float, copy=True)
        rot = np.asarray(row["face_transform"], dtype=float)
        if (xyz.shape != (len(EXPRESSION_POINTS)-2, 3) or rot.shape != (4, 4)
                or not np.isfinite(xyz).all() or not np.isfinite(rot).all()):
            return None
        xyz *= [width, -height, -width]
        span = np.linalg.norm(xyz[1] - xyz[0])
        if span < 10:
            return None
        local = (xyz - .5 * (xyz[0] + xyz[1])) @ rot[:3, :3] / span
        p = dict(zip(EXPRESSION_POINTS, local))
        y = {k: float(v[1]) for k, v in p.items()}
        mid = .5 * (y[13] + y[14])
        return Cues(
            chin=y[2] - .5 * (y[152] + y[175]),
            width=float(p[291][0] - p[61][0]),
            corners=(y[291]-mid, y[61]-mid),
            inner=(y[336], y[107]), outer=(y[334], y[105]),
            lids=(y[386]-y[374], y[159]-y[145]), gap=gap,
            span_pixels=float(np.linalg.norm(xyz[1,:2]-xyz[0,:2])),
        )
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


def unit(value: float) -> float:
    return max(0., min(1., value))


def solve(raw: dict[str, float], cue: Cues, rest: Cues) -> dict[str, float]:
    """Solve display weights only. Absent controls are not observations."""
    pose = avatar_response(raw)
    # Chin displacement is relative to the base of the nose. No lip distance
    # enters the jaw drive. Blend independent cues and limit excessive motion.
    if "jawOpen" in raw:
        chin = unit((cue.chin - rest.chin - .006) * 4.9)
        estimate = raw["jawOpen"]
        pose["jawOpen"] = min(.72, max(estimate, .80 * chin + .20 * estimate))
    smile_width = cue.width - rest.width
    for i, side in enumerate(("Left", "Right")):
        def adjust(key: str, value: float):
            if key + side in pose:
                pose[key + side] = unit(value)

        # Preserve asymmetric movement and suppress tracker bias at rest.
        blink = unit((.91*rest.lids[i] - cue.lids[i]) / max(.04, rest.lids[i] * .70))
        adjust("eyeBlink", .76 * blink + .24 * pose.get("eyeBlink"+side, 0))
        adjust("eyeWide", .52 * unit((cue.lids[i]-rest.lids[i]) / .034))
        brow = cue.outer[i] - rest.outer[i]
        inner = cue.inner[i] - rest.inner[i]
        adjust("browOuterUp", .45 * pose.get("browOuterUp"+side, 0) + .55 * unit((brow+.01)*12))
        adjust("browDown", .5 * pose.get("browDown"+side, 0) + .65 * unit(-inner*20))
        lift = cue.corners[i] - rest.corners[i]
        smile = .72 * raw.get("mouthSmile"+side, 0) + .28 * unit(5*smile_width + 4*lift)
        adjust("mouthSmile", smile)
        adjust("cheekSquint", .25 * smile + .18 * raw.get("eyeSquint"+side, 0))
        # On this rig press also raises the lip corners. Stretch pulls them
        # down, so use less stretch in a broad, upward-curving smile.
        corner = unit(9 * lift)
        adjust("mouthPress", raw.get("mouthPress"+side, 0) + .46*corner*smile)
        adjust("mouthFrown", max(pose.get("mouthFrown"+side, 0), .65 * unit(-lift*12)))
        adjust("mouthStretch", .38*raw.get("mouthStretch"+side, 0) + unit((smile_width-.11)*4)*.42)
        adjust("mouthLowerDown", .50*raw.get("mouthLowerDown"+side, 0))
        for direction in ("In", "Out", "Down", "Up"):
            key = "eyeLook"+direction
            amount = raw.get(key+side, 0)
            adjust(key, max(0., amount-.07) * (1 - .90*blink) * (.58 if direction in ("Up", "Down") else .90))

    if "browInnerUp" in pose:
        pose["browInnerUp"] = .55 * raw["browInnerUp"] + .45 * unit((sum(cue.inner)-sum(rest.inner))*6)
    if "mouthPucker" in pose:
        pose["mouthPucker"] = unit(.72*raw["mouthPucker"] + .32*unit(-smile_width*7))
    for name in ("mouthRollLower", "mouthRollUpper"):
        if name in pose:
            # The original roll pulls the surface through the teeth at
            # high weights. Keep some lip compression without that crossing.
            pose[name] = min(.32, .55 * pose[name])

    if "lipSeparation" in pose and "mouthClose" in pose:
        # Approximate vertical displacements (mm) of Head_Mesh center seam
        # vertices 3459 and 2291 in avaturn_lip_candidate_strict.glb.
        def pair(name):
            return pose.get(name+"Left", 0) + pose.get(name+"Right", 0)
        opening = (34.8*pose.get("jawOpen", 0) + 17.2*pose.get("mouthFunnel", 0)
                   + 3.7*pose.get("mouthPucker", 0) + 3.2*pair("mouthUpperUp")
                   + 4.66*pair("mouthLowerDown") - .43*pair("mouthSmile")
                   - 6.1*pose.get("mouthShrugLower", 0) + 5.46*pose.get("mouthShrugUpper", 0)
                   - 2.9*pose.get("mouthRollLower", 0) - 2.1*pose.get("mouthRollUpper", 0))
        residual = max(0., 88.*cue.gap - .45) - opening
        pose["lipSeparation"] = min(unit(residual / 18.8), unit(cue.gap / .18))
        pose["mouthClose"] = unit(-residual / 34.2)
    return pose


def prepare_response(metadata: dict, frames: list[dict], times: list[float]) -> None:
    """Precompute a deterministic clip-relative response for arbitrary seeking."""
    if metadata.get("landmark_indices") != list(EXPRESSION_POINTS):
        return
    cues = [read_cues(f["source"]) if f["head"] is not None else None for f in frames]
    good = [c for c in cues if c is not None]
    if len(good) < 12:
        return
    def pair(attr, percentile):
        return tuple(np.percentile([getattr(c, attr) for c in good], percentile, axis=0).tolist())
    rest = Cues(float(np.percentile([c.chin for c in good], 18)),
                median(c.width for c in good), pair("corners", 40), pair("inner", 50),
                pair("outer", 50), pair("lids", 65), 0., 0.)
    poses = [solve(f["held"], c, rest) if c else None for f, c in zip(frames, cues)]
    held = None
    for i, (frame, pose) in enumerate(zip(frames, poses)):
        if pose:
            frame["eye_span"] = cues[i].span_pixels
            # Small symmetric filter for single-frame noise. Avoid smearing
            # blinks or transferring an expression over a cut or missing frame.
            neighbors = [poses[j] for j in (i-1, i+1) if 0 <= j < len(frames)
                         and poses[j] and abs(times[i]-times[j]) < .065
                         and .75 < cues[i].span_pixels / max(1., cues[j].span_pixels) < 1.33
                         and abs(frames[j]["head"][0]-frame["head"][0]) < 7]
            held = {}
            for name, v in pose.items():
                w = .08 if name.startswith(("eyeBlink", "mouth", "lip", "jaw")) else .22
                held[name] = unit((v + w*sum(n.get(name, v) for n in neighbors))/(1+w*len(neighbors)))
        elif frame["valid"]:
            held = None
        if held is not None:
            frame["fitted"] = held
