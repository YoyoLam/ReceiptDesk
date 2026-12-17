"""Generate the two original UI graphics at build time (requires Pillow)."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

dest = Path(__file__).parent
S = 4


def canvas(w, h):
    return Image.new("RGBA", (w * S, h * S))


def rect(im, box, r, fill, outline=None):
    ImageDraw.Draw(im).rounded_rectangle(
        tuple(int(z * S) for z in box), radius=int(r * S), fill=fill, outline=outline, width=S
    )


def line(im, pts, fill, width):
    ImageDraw.Draw(im).line(
        [(int(x * S), int(y * S)) for x, y in pts], fill, width=int(width * S), joint="curve"
    )


def dot(im, x, y, r, color):
    ImageDraw.Draw(im).ellipse(tuple(int(t * S) for t in (x - r, y - r, x + r, y + r)), color)


def paste(im, layer, x, y, angle=0):
    if angle:
        layer = layer.rotate(angle, resample=Image.Resampling.BICUBIC)
    im.alpha_composite(layer, (int(x * S), int(y * S)))


def mark(im, x, y, r):
    dot(im, x, y, r + 2, "#ffffff")
    dot(im, x, y, r, "#00a77f")
    line(
        im,
        [(x - r * 0.5, y), (x - r * 0.12, y + r * 0.36), (x + r * 0.52, y - r * 0.35)],
        "white",
        r * 0.22,
    )


ico = canvas(128, 128)
rect(ico, (2, 2, 126, 126), 31, "#007a66")
rect(ico, (28, 23, 91, 105), 8, "#ffffff")
for y, w in [(42, 35), (57, 41), (72, 23)]:
    rect(ico, (40, y, 40 + w, y + 6), 3, "#008570")
mark(ico, 90, 88, 25)
ico.save(dest / "desk.ico", sizes=[(i, i) for i in (16, 24, 32, 48, 64, 128, 256)])
ico.resize((108, 108), Image.Resampling.LANCZOS).save(dest / "logo.png")
art = canvas(304, 196)
for x, y, r, col in [(148, 99, 88, "#ebf8f4"), (64, 117, 29, "#f4faf8"), (237, 84, 23, "#eff8f6")]:
    dot(art, x, y, r, col)
for x, y, r, col in [
    (47, 76, 3, "#9bdacc"),
    (255, 130, 3, "#80c4ba"),
    (222, 33, 2.5, "#70bcaa"),
    (86, 32, 2, "#a4ceec"),
]:
    dot(art, x, y, r, col)
for x, y, r, c in [
    (64, 54, 6, "#5cbaa7"),
    (250, 63, 8, "#55b49a"),
    (42, 142, 5, "#a7d4cb"),
    (204, 19, 4, "#5f9fb5"),
]:
    line(art, [(x - r, y), (x + r, y)], c, 2)
    line(art, [(x, y - r), (x, y + r)], c, 2)
shadow = canvas(304, 196)
ImageDraw.Draw(shadow).ellipse((79 * S, 150 * S, 227 * S, 173 * S), "#13564632")
paste(art, shadow.filter(ImageFilter.GaussianBlur(6 * S)), 0, 0)
rect(art, (77, 60, 148, 104), 11, "#087a68")
rect(art, (77, 71, 220, 159), 10, "#087a68")
for x, y, angle, col in [(73, 31, 13, "#cff0e8"), (106, 17, -10, "#fff")]:
    sheet = canvas(120, 138)
    rect(sheet, (17, 12, 103, 124), 7, col, "#badcd5")
    rect(sheet, (29, 26, 61, 32), 2, "#21a78d")
    rect(sheet, (29, 44, 88, 48), 1, "#cadfdf")
    rect(sheet, (29, 55, 80, 59), 1, "#cadfdf")
    rect(sheet, (29, 66, 89, 70), 1, "#cadfdf")
    paste(art, sheet, x, y, angle)
for j in range(70):
    f = j / 69
    rgb = tuple(round(a + (b - a) * f) for a, b in zip((71, 196, 166), (13, 152, 128)))
    edge = abs(f * 2 - 1)
    offset = 10 * (1 - f)
    corner = 9 * (1 - (1 - max(0, (edge - 0.74) / 0.26) ** 2) ** 0.5)
    line(art, [(78 + offset + corner, 92 + j), (221 + offset - corner, 92 + j)], rgb, 1.35)
rect(art, (98, 110, 124, 114), 2, "#dbfff6")
rect(art, (98, 120, 136, 123), 1.5, "#abeddb")
mark(art, 214, 145, 23)
art.resize((608, 392), Image.Resampling.LANCZOS).save(dest / "welcome.png")
