#!/usr/bin/env python3
"""Îmbunătățește portretele din site/continut/portrete/ (mărire, claritate, contrast).

Fotografiile din fișe sunt decupaje mici din capturi (unele sub 100 px), așa că
pe ecran apar estompate. Scriptul le mărește cu filtru Lanczos, le accentuează
contururile și corectează contrastul, păstrând numele fișierelor.
Necesită Pillow (pip install pillow). Se rulează o singură dată, după extrage_registru.py:
    python3 site/imbunatateste_portrete.py
Originalele rămân în istoricul Git și în fișele din registru.
"""
import glob
import os

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "continut", "portrete")
TINTA = 400   # latura mică după mărire (px)
MAX_FACTOR = 5


def imbunatateste(path):
    im = Image.open(path)
    im.load()
    alpha = im.getchannel("A") if im.mode in ("RGBA", "LA") else None
    rgb = im.convert("RGB")
    factor = min(MAX_FACTOR, max(1.0, TINTA / min(rgb.size)))
    if factor > 1:
        size = (round(rgb.width * factor), round(rgb.height * factor))
        rgb = rgb.resize(size, Image.LANCZOS)
        alpha = alpha.resize(size, Image.LANCZOS) if alpha else None
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.6 * factor ** 0.5, percent=90, threshold=2))
    rgb = ImageOps.autocontrast(rgb, cutoff=0.8)
    rgb = ImageEnhance.Color(rgb).enhance(1.08)
    if path.lower().endswith(".png"):
        if alpha:
            rgb.putalpha(alpha)
        rgb.save(path, optimize=True)
    else:
        rgb.save(path, quality=92, optimize=True, progressive=True)
    return im.size, rgb.size


def main():
    for f in sorted(glob.glob(os.path.join(DIR, "*"))):
        a, b = imbunatateste(f)
        print("%-32s %s -> %s" % (os.path.basename(f), a, b))


if __name__ == "__main__":
    main()
