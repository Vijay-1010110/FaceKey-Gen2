"""Make a labeled photo / earlier rig / revised rig comparison sheet.

These are exploratory visual comparisons, not cross-identity accuracy tests.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from photo_contact_sheet import face_crop, roll_annotation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", required=True, help="Reference filenames to show")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    photos = json.loads(args.scores.read_text(encoding="utf-8"))["samples"]
    manifests = [json.loads((path / "renders.json").read_text(encoding="utf-8")) for path in (args.before, args.after)]
    for manifest in manifests:
        if len(manifest["samples"]) != len(photos) or any(
            Path(photo["image"]).resolve() != Path(render["image"]).resolve()
            for photo, render in zip(photos, manifest["samples"])
        ):
            raise ValueError("Photo and render manifests must contain identical images in order")
    indices = []
    for name in args.cases:
        matches = [i for i, photo in enumerate(photos) if Path(photo["image"]).name == name]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one reference named {name}")
        indices.append(matches[0])
    width, tile, gap, top, row = 1250, 300, 18, 110, 360
    sheet = Image.new("RGB", (width, top + len(indices) * row + 90), "#f4f2ef")
    draw = ImageDraw.Draw(sheet)
    try:
        title, text, small = (ImageFont.truetype("arial.ttf", n) for n in (23, 18, 15))
    except OSError:
        title = text = small = ImageFont.load_default()
    draw.text((18, 10), "FaceKey photo comparison — illustrative, not accuracy", font=title, fill="#16191d")
    for x, label in ((18, "Reference"), (335, "Earlier rig"), (652, "Revised rig"), (970, "Input estimates")):
        draw.text((x, 48), label, font=text, fill="#242830")
    for row_index, i in enumerate(indices):
        y = top + row_index * row
        sample = photos[i]
        draw.text((18, y - 24), Path(sample["image"]).name, font=small, fill="#242830")
        ref = face_crop(Path(sample["image"]), sample, tile)
        sheet.paste(ref, (18 + (tile-ref.width)//2, y + (tile-ref.height)//2))
        for x, directory, manifest in zip((335, 652), (args.before, args.after), manifests):
            entry = manifest["samples"][i]
            if entry.get("render"):
                with Image.open(directory / entry["render"]) as image:
                    render = ImageOps.contain(image.convert("RGB"), (tile, tile))
                sheet.paste(render, (x + (tile-render.width)//2, y + (tile-render.height)//2))
            else:
                draw.text((x, y+20), "Missing: " + str(entry.get("status")), font=small, fill="#a02020")
        values = sample.get("controls") or {}
        def val(name: str) -> str:
            value = values.get(name)
            return f"{value:.2f}" if isinstance(value, (int, float)) else "missing"
        lines = [f"Jaw estimate: {val('jawOpen')}", f"Lip-gap control: {val('lipSeparation')}",
                 f"Blink L/R: {val('eyeBlinkLeft')} / {val('eyeBlinkRight')}",
                 roll_annotation(sample), "", "Different identity and pose;", "not a ground-truth error."]
        for offset, line in enumerate(lines):
            draw.text((970, y+12+offset*24), line, font=small,
                      fill="#a02020" if "REVIEW > 30 deg" in line else "#242830")
    footer = top + len(indices) * row
    draw.text((18, footer+8), "Photo creators and licences: experiments/photo_references/README.md", font=small, fill="#242830")
    draw.text((18, footer+32), "Lip-gap control is the 2D ratio / 0.30, clipped; all controls are uncalibrated.", font=small, fill="#242830")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.output)


if __name__ == "__main__":
    main()
