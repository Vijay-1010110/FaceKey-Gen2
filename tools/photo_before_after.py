"""Create a local reference / baseline / candidate visual comparison."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from photo_contact_sheet import face_crop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    samples = json.loads(args.scores.read_text(encoding="utf-8"))["samples"]
    before = json.loads((args.before / "renders.json").read_text(encoding="utf-8"))["samples"]
    after = json.loads((args.after / "renders.json").read_text(encoding="utf-8"))["samples"]
    if len(samples) != len(before) or len(samples) != len(after):
        raise ValueError("Photo and render counts differ")
    if any(Path(p["image"]).resolve() != Path(b["image"]).resolve() or
           Path(p["image"]).resolve() != Path(a["image"]).resolve()
           for p, b, a in zip(samples, before, after)):
        raise ValueError("Photo and render identities differ")
    try:
        regular, small, title = (ImageFont.truetype("arial.ttf", n) for n in (18, 15, 24))
    except OSError:
        regular = small = title = ImageFont.load_default()
    cell, top, row = 300, 90, 370
    canvas = Image.new("RGB", (1210, top + row * len(samples) + 70), "#f5f3f0")
    draw = ImageDraw.Draw(canvas)
    draw.text((18, 10), "Photo comparison: qualitative, not an accuracy score", font=title, fill="#1d2126")
    for x, label in ((18, "Reference (landmark crop)"), (328, "Previous rig"), (638, "Revised rig"), (948, "Model estimates")):
        draw.text((x, 46), label, font=regular, fill="#1d2126")
    for i, (sample, old, new) in enumerate(zip(samples, before, after)):
        y = top + i * row
        source = Path(sample["image"])
        draw.text((18, y - 20), source.name, font=small, fill="#1d2126")
        try:
            face = face_crop(source, sample, cell)
            canvas.paste(face, (18 + (cell - face.width) // 2, y + (cell - face.height) // 2))
        except (OSError, ValueError):
            draw.text((18, y + 20), "Unreadable reference", font=small, fill="#b02020")
        for x, directory, item in ((328, args.before, old), (638, args.after, new)):
            if item.get("render"):
                with Image.open(directory / item["render"]) as image:
                    rig = ImageOps.contain(image.convert("RGB"), (cell, cell))
                canvas.paste(rig, (x + (cell - rig.width) // 2, y + (cell - rig.height) // 2))
            else:
                draw.text((x, y + 20), "No render: " + str(item.get("status")), font=small, fill="#b02020")
        controls = sample.get("controls") or {}
        jaw = controls.get("jawOpen")
        score = f"{jaw:.2f}" if isinstance(jaw, (int, float)) else "missing"
        draw.text((948, y + 8), "jawOpen: " + score, font=small, fill="#1d2126")
        draw.text((948, y + 35), "Not a measurement", font=small, fill="#1d2126")
        draw.text((948, y + 58), "of jaw rotation.", font=small, fill="#1d2126")
        draw.text((18, y + 315), "Source and character differ in identity, proportions, pose and styling; inspect visually.", font=small, fill="#1d2126")
    footer = top + row * len(samples)
    draw.text((18, footer + 10), "Attribution and image licenses: experiments/photo_references/README.md", font=small, fill="#1d2126")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(args.output)


if __name__ == "__main__":
    main()
