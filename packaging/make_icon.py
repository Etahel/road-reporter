"""Draw the app icon (assets/ewidencja.ico): a blue rounded square with "km" and a small odometer arc.

Run once (or after changing the design): python packaging/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
S = 256
BLUE, WHITE = (31, 95, 153, 255), (255, 255, 255, 255)

img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([8, 8, S - 8, S - 8], radius=48, fill=BLUE)
# odometer arc with a needle
d.arc([44, 40, S - 44, S - 48], start=200, end=340, fill=WHITE, width=14)
d.line([S // 2, 140, 182, 82], fill=WHITE, width=12)
d.ellipse([S // 2 - 14, 126, S // 2 + 14, 154], fill=WHITE)
font_file = next((p for p in [Path("C:/Windows/Fonts/arialbd.ttf"),
                              Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")] if p.exists()), None)
font = ImageFont.truetype(str(font_file), 92) if font_file else ImageFont.load_default()
d.text((S // 2, 200), "km", font=font, fill=WHITE, anchor="mm")

out = ROOT / "assets" / "ewidencja.ico"
out.parent.mkdir(exist_ok=True)
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(out.with_suffix(".png"))
print(f"Saved {out}")
