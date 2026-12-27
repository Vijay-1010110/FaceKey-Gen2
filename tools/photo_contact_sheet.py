"""Create a visual inspection sheet from local photos and Blender renders."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


def roll_annotation(sample: dict) -> str:
    """Return an explicit 2D roll review cue; unknown is not a clean check."""
    mapping = sample.get("lip_gap_mapping") or {}
    roll = sample.get("roll_degrees", mapping.get("roll_degrees"))
    flags = sample.get("review_flags", mapping.get("review_flags"))
    if isinstance(roll, bool) or not isinstance(roll, (int, float)) or not math.isfinite(roll):
        return "In-plane roll: unknown"
    if not isinstance(flags, list):
        suffix = " (review unknown)"
    else:
        suffix = " (REVIEW > 30 deg)" if "large_in_plane_roll" in flags else ""
    return f"In-plane roll: {roll:+.1f} deg{suffix}"


def face_crop(path: Path, sample: dict, size: int) -> Image.Image:
    with Image.open(path) as im:
        image = ImageOps.exif_transpose(im).convert("RGB")
    points = sample.get("landmarks_normalized") or []
    good = [(p[0] * image.width, p[1] * image.height) for p in points
            if len(p) >= 2 and isinstance(p[0], (int, float)) and isinstance(p[1], (int, float))
            and math.isfinite(p[0]) and math.isfinite(p[1])]
    if good:
        xs, ys = zip(*good)
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        side = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.65
        box = (max(0, round(cx - side / 2)), max(0, round(cy - side / 2)),
               min(image.width, round(cx + side / 2)), min(image.height, round(cy + side / 2)))
        if box[2] > box[0] and box[3] > box[1]:
            image = image.crop(box)
    return ImageOps.contain(image, (size, size))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--renders", type=Path, required=True, help="Blender output directory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    scores = json.loads(args.scores.read_text(encoding="utf-8"))["samples"]
    manifest = json.loads((args.renders / "renders.json").read_text(encoding="utf-8"))
    renders = manifest["samples"]
    if len(scores) != len(renders):
        raise ValueError("Score and render sample counts differ")
    if any(Path(a["image"]).resolve() != Path(b["image"]).resolve() for a, b in zip(scores, renders)):
        raise ValueError("Score and render samples do not match")
    thumb, row, top = 300, 350, 95
    sheet = Image.new("RGB", (960, top + row * len(scores) + 90), "#f4f2ef")
    draw = ImageDraw.Draw(sheet)
    try:
        regular, small, title = (ImageFont.truetype("arial.ttf", n) for n in (18, 15, 23))
    except OSError:
        regular = small = title = ImageFont.load_default()
    draw.text((18, 10), "FaceKey still-photo comparison — estimated controls, not ground truth", font=title, fill="#16191d")
    draw.text((18, 43), "Reference photo (landmark crop)", font=regular, fill="#242830")
    draw.text((335, 43), "Maria: live mapping (gains logged)", font=regular, fill="#242830")
    draw.text((655, 43), "Estimated controls / proxy (0–1)", font=regular, fill="#242830")
    for i, (sample, render) in enumerate(zip(scores, renders)):
        y = top + i * row
        source = Path(sample["image"])
        draw.text((18, y - 23), source.name, font=small, fill="#242830")
        try:
            ref = face_crop(source, sample, thumb)
            sheet.paste(ref, (18 + (thumb - ref.width) // 2, y + (thumb - ref.height) // 2))
        except (OSError, ValueError):
            draw.text((18, y + 30), "Reference could not be read", font=small, fill="#a02020")
        if render.get("render"):
            with Image.open(args.renders / render["render"]) as im:
                rig = ImageOps.contain(im.convert("RGB"), (thumb, thumb))
            sheet.paste(rig, (335 + (thumb - rig.width) // 2, y + (thumb - rig.height) // 2))
        else:
            draw.text((335, y + 30), "No reliable render: " + str(render.get("status")), font=small, fill="#a02020")
        controls = sample.get("controls") or {}
        matched = set(manifest.get("matched_controls", controls.keys()))
        unmapped = sorted(((value, name) for name, value in (sample.get("blendshape_scores") or {}).items()
                           if name not in matched and isinstance(value, (int, float)) and math.isfinite(value)
                           and value >= .4), reverse=True)
        def value(name):
            number = controls.get(name)
            return f"{number:.2f}" if isinstance(number, (int, float)) and math.isfinite(number) else "missing"
        lines = [f"jawOpen: {value('jawOpen')}",
                 f"lip gap control: {value('lipSeparation')}",
                 f"blink L / R: {value('eyeBlinkLeft')} / {value('eyeBlinkRight')}",
                 f"smile L / R: {value('mouthSmileLeft')} / {value('mouthSmileRight')}",
                 f"frown L / R: {value('mouthFrownLeft')} / {value('mouthFrownRight')}",
                 roll_annotation(sample),
                 "", "Unmapped model scores >= 0.40:"]
        lines.extend([f"{name}: {score:.2f}" for score, name in unmapped[:3]] or ["None"])
        lines += ["", "Different identity and pose;", "compare expression visually."]
        for j, line in enumerate(lines):
            draw.text((655, y + 12 + 20 * j), line, font=small,
                      fill="#a02020" if "REVIEW > 30 deg" in line else "#242830")
    footer = top + row * len(scores)
    draw.text((18, footer + 8), "Original photo licenses and authors: see experiments/photo_references/README.md.", font=small, fill="#242830")
    draw.text((18, footer + 30), "Roll >30 degrees prompts review; it is not an occlusion or confidence test.", font=small, fill="#242830")
    draw.text((18, footer + 52), "Results are not calibrated, clinical, or a cross-person accuracy measurement.", font=small, fill="#242830")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.output)


if __name__ == "__main__":
    main()
