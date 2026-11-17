"""Genera app/assets/icon.ico (chiave verde stilizzata)."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(sys.argv[1])
S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((8, 8, S - 8, S - 8), radius=52, fill=(18, 22, 28, 255))
# checkerboard (trasparenza) nella meta' destra
c = 24
for y in range(40, 216, c):
    for x in range(128, 216, c):
        if ((x // c) + (y // c)) % 2 == 0:
            d.rectangle((x, y, x + c - 1, y + c - 1), fill=(70, 76, 86, 255))
# meta' sinistra green screen
d.rectangle((40, 40, 127, 215), fill=(0, 200, 90, 255))
# chiave
d.ellipse((60, 70, 150, 160), outline=(255, 255, 255, 255), width=16)
d.rectangle((140, 108, 210, 124), fill=(255, 255, 255, 255))
d.rectangle((182, 124, 196, 150), fill=(255, 255, 255, 255))
d.rectangle((160, 124, 172, 142), fill=(255, 255, 255, 255))
out.parent.mkdir(parents=True, exist_ok=True)
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(out.with_suffix(".png"))
print("ok", out)
