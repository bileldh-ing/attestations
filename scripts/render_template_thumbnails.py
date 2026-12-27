"""Génère les vignettes haute résolution de la bibliothèque (templates/*/thumbnail.png).

Usage : python -m scripts.render_template_thumbnails [--width 1400] [--only slug,slug]
Les images de démonstration (logo, signature, cachet, QR) sont synthétiques.
"""
from __future__ import annotations

import argparse
import sys
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from services.html_template_service import RenderAssets, build_document, page_dimensions  # noqa: E402
from services.library_service import SAMPLE_VALUES, list_library  # noqa: E402
from services.render_service import ChromiumRenderer  # noqa: E402
from services.verification_service import create_qr_png  # noqa: E402

DEMO_DIR = ROOT / "data" / "demo_assets"


def _font(size: int):
    for candidate in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def demo_assets() -> RenderAssets:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    logo = Image.new("RGBA", (520, 220), (0, 0, 0, 0))
    d = ImageDraw.Draw(logo)
    d.rounded_rectangle((10, 30, 170, 190), radius=28, fill=(23, 105, 170, 255))
    d.text((52, 62), "IS", font=_font(80), fill="white")
    d.text((190, 70), "ISSAT", font=_font(64), fill=(24, 59, 86, 255))
    d.text((192, 140), "DÉMO", font=_font(30), fill=(88, 113, 138, 255))
    sig = Image.new("RGBA", (600, 240), (0, 0, 0, 0))
    d = ImageDraw.Draw(sig)
    points = [(30, 170), (90, 60), (130, 180), (190, 70), (240, 170), (300, 90), (360, 160), (430, 80), (560, 120)]
    d.line(points, fill=(20, 40, 90, 255), width=7, joint="curve")
    d.line([(60, 200), (520, 190)], fill=(20, 40, 90, 255), width=4)
    stamp = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(stamp)
    d.ellipse((10, 10, 390, 390), outline=(30, 80, 160, 210), width=14)
    d.ellipse((60, 60, 340, 340), outline=(30, 80, 160, 210), width=5)
    d.text((112, 165), "DÉMO", font=_font(60), fill=(30, 80, 160, 210))
    paths = {}
    for name, image in (("logo", logo), ("signature", sig), ("stamp", stamp)):
        path = DEMO_DIR / f"{name}.png"
        image.save(path)
        paths[name] = path
    return RenderAssets(logo=paths["logo"], signature=paths["signature"], stamp=paths["stamp"],
                        qr_png=create_qr_png("https://attestations.example.org/verify?token=demo-demo-demo-demo"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=1400)
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    only = {s for s in args.only.split(",") if s}
    assets = demo_assets()
    with ChromiumRenderer() as renderer:
        for template in list_library():
            if only and template.slug not in only:
                continue
            page = template.page
            document = build_document(template.html, template.css, page, values=SAMPLE_VALUES,
                                      row=SAMPLE_VALUES, assets=assets, title=template.name)
            png = renderer.png(document, width_px=args.width, page_mm=page_dimensions(page))
            image = Image.open(BytesIO(png)).convert("RGB")
            image.save(template.thumbnail, optimize=True)
            print(f"{template.slug}: {image.size[0]}x{image.size[1]}")


if __name__ == "__main__":
    main()
