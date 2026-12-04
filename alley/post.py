"""Stage 8 post-processing (glow, contrast, film grain) + reel-style captions."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "renders", "raw")
OUT = os.path.join(HERE, "renders")
FONT = "/usr/share/fonts/opentype/inter/Inter-ExtraBold.otf"

STEPS = [
    ("model", "the real shapes"),
    ("base colour", "one flat colour each"),
    ("texture", "dirt, cracks and stains"),
    ("shading", "wet, shiny or dull"),
    ("lighting", "street lamp + blue window"),
    ("fog", "now you can see the light"),
    ("rain", "drops, splashes, rings"),
    ("post-processing", "glow, contrast, film grain"),
]


def postprocess(img, seed=3):
    a = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
    # glow: bright parts, blurred at two radii, added back
    lum = a.mean(axis=2, keepdims=True)
    bright = np.clip((a - 0.55) * 2.2, 0, 1) * (lum > 0.4)
    bi = Image.fromarray((bright * 255).astype(np.uint8))
    g1 = np.asarray(bi.filter(ImageFilter.GaussianBlur(8))).astype(np.float32) / 255
    g2 = np.asarray(bi.filter(ImageFilter.GaussianBlur(40))).astype(np.float32) / 255
    a = a + 0.5 * g1 + 0.45 * g2 * np.array([1.0, 0.85, 0.7])
    # contrast S-curve + colour grade (teal shadows, warm highlights)
    a = np.clip(a, 0, 1)
    a = a * a * (3 - 2 * a) * 0.55 + a * 0.45
    l = a.mean(axis=2, keepdims=True)
    a = a + (1 - l) * np.array([-0.01, 0.0, 0.025]) + l * np.array([0.03, 0.01, -0.03])
    # vignette
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    a *= (1 - 0.35 * np.clip(r - 0.5, 0, 1) ** 1.5)[..., None]
    # film grain
    rng = np.random.default_rng(seed)
    a += rng.normal(0, 0.035, (h, w, 1))
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))


def caption(img, n, title, sub):
    img = img.convert("RGB").copy()
    w, h = img.size
    s = w / 540
    d = ImageDraw.Draw(img)
    yellow, black, white = (247, 214, 84), (15, 15, 15), (255, 255, 255)
    # progress bar
    seg_w, gap, y0 = 38 * s, 6 * s, 70 * s
    x0 = (w - (8 * seg_w + 7 * gap)) / 2
    for i in range(8):
        x = x0 + i * (seg_w + gap)
        d.rounded_rectangle([x, y0, x + seg_w, y0 + 8 * s], radius=4 * s,
                            fill=yellow if i < n else (110, 110, 110), outline=black, width=max(1, int(s)))
    # number
    f_num = ImageFont.truetype(FONT, int(70 * s))
    d.text((w / 2, y0 + 65 * s), str(n), font=f_num, fill=yellow, anchor="mm",
           stroke_width=int(5 * s), stroke_fill=black)
    # pill label
    f_t = ImageFont.truetype(FONT, int(40 * s))
    tb = d.textbbox((0, 0), title, font=f_t)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    cy = h * 0.62
    d.rounded_rectangle([w / 2 - tw / 2 - 22 * s, cy - th / 2 - 16 * s,
                         w / 2 + tw / 2 + 22 * s, cy + th / 2 + 16 * s], radius=34 * s, fill=yellow)
    d.text((w / 2, cy), title, font=f_t, fill=black, anchor="mm")
    f_s = ImageFont.truetype(FONT, int(22 * s))
    d.text((w / 2, cy + 52 * s), sub, font=f_s, fill=white, anchor="mm",
           stroke_width=int(3 * s), stroke_fill=black)
    return img


frames = []
for i, (t, sub) in enumerate(STEPS, start=1):
    src = os.path.join(RAW, "stage%d.png" % min(i, 7))
    im = Image.open(src).convert("RGB")
    if i == 8:
        im = postprocess(im)
        im.save(os.path.join(OUT, "final_clean.png"))
    fr = caption(im, i, t, sub)
    fr.save(os.path.join(OUT, "step%d.png" % i))
    frames.append(fr)

# contact sheet 4x2
w, h = frames[0].size
sw, sh = w // 2, h // 2
sheet = Image.new("RGB", (sw * 4, sh * 2), (0, 0, 0))
for i, fr in enumerate(frames):
    sheet.paste(fr.resize((sw, sh), Image.LANCZOS), ((i % 4) * sw, (i // 4) * sh))
sheet.save(os.path.join(OUT, "contact_sheet.jpg"), quality=90)
print("ok")
