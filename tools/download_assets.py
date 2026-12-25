#!/usr/bin/env python3
"""Download Canon Alex product photography, logo and fonts into the Flask static folder.

Source of truth: source/products_site.json (extracted from https://myshp.link/canon-alex)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "source" / "products_site.json"
STATIC = ROOT / "canon" / "static"
PHOTO_BASE = "https://photo.myshp.link/"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"


def fetch(url: str, dest: Path, retries: int = 3) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 500:
        return True
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) < 200:
                raise ValueError("tiny file")
            dest.write_bytes(data)
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"  retry {attempt + 1} {url}: {exc}")
    return False


def main() -> int:
    products = json.loads(SRC.read_text(encoding="utf-8"))
    failed = []
    total = 0
    for p in products:
        slug = p["slug"]
        imgs = sorted(p.get("product_images") or [], key=lambda i: i.get("sort_order", 0))
        for idx, im in enumerate(imgs):
            key = im["object_key"]
            ext = ".webp" if key.lower().endswith(".webp") else ".jpg"
            dest = STATIC / "products" / slug / f"{idx + 1}{ext}"
            ok = fetch(PHOTO_BASE + key, dest)
            total += 1
            if not ok:
                failed.append((slug, idx, key))
    # store logo
    logo_key = "user_01MA9RWDD8EMHFHDNX3CZ4DFWS/t640_860d5256-e008-4086-bdb6-32f45e063db0.webp"
    brand_dir = STATIC / "brand"
    brand_dir.mkdir(parents=True, exist_ok=True)
    fetch(PHOTO_BASE + logo_key, brand_dir / "canon-alex-logo-original.webp")

    # Trim logo to its visible content + make transparent PNG for header/footer
    if (brand_dir / "canon-alex-logo-original.webp").exists():
        im = Image.open(brand_dir / "canon-alex-logo-original.webp").convert("RGB")
        # bounding box of non-white pixels
        from PIL import ImageChops

        bg = Image.new("RGB", im.size, (255, 255, 255))
        diff = ImageChops.difference(im, bg).convert("L").point(lambda x: 255 if x > 24 else 0)
        bbox = diff.getbbox()
        if bbox:
            pad = 24
            bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad), min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad))
            trimmed = im.crop(bbox)
            trimmed.save(brand_dir / "canon-alex-logo.png", optimize=True)
            # square mark: fit trimmed into 512x512 white/transparent canvas
            rgba = trimmed.convert("RGBA")
            datas = rgba.getdata()
            new_data = [(r, g, b, 0 if (r > 244 and g > 244 and b > 244) else a) for (r, g, b, a) in datas]
            rgba.putdata(new_data)
            rgba.save(brand_dir / "canon-alex-logo-transparent.png", optimize=True)
            # icons
            canvas = Image.new("RGBA", (512, 512), (255, 255, 255, 255))
            ratio = min(440 / rgba.width, 300 / rgba.height)
            resized = rgba.resize((int(rgba.width * ratio), int(rgba.height * ratio)), Image.LANCZOS)
            canvas.alpha_composite(resized, ((512 - resized.width) // 2, (512 - resized.height) // 2))
            canvas.convert("RGB").save(brand_dir / "icon-512.png", optimize=True)
            canvas.resize((192, 192), Image.LANCZOS).convert("RGB").save(brand_dir / "icon-192.png", optimize=True)
            print("brand trimmed:", bbox, "->", trimmed.size)
        else:
            shutil.copy(brand_dir / "canon-alex-logo-original.webp", brand_dir / "canon-alex-logo.png")
    print(f"downloaded {total} product images, failed: {len(failed)}")
    for f in failed:
        print("  FAILED", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
