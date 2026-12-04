import io
import math

from PIL import Image, ImageDraw, ImageFont, ImageOps

Image.MAX_IMAGE_PIXELS = 120_000_000  # museum scans are big, but not decompression-bomb big
# Streamable HTTP caps one server-sent event at 1 MiB; base64 adds a third, text needs room too.
RESULT_BUDGET = 650_000


def load(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    im.draft("RGB", (1600, 1600))  # JPEG: decode downscaled, much faster for huge originals
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def dhash(im: Image.Image, size: int = 8) -> int:
    g = im.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = g.tobytes()
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (px[row * (size + 1) + col] > px[row * (size + 1) + col + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def contact_sheet(items: list[tuple[str, Image.Image | None]], cell: int = 220, max_width: int = 1600) -> bytes:
    """Grid of thumbnails, each labelled with its id, so one image shows the model a whole result set."""
    cols = max(1, min(len(items), max_width // cell, math.ceil(math.sqrt(len(items) * 1.6))))
    rows = math.ceil(len(items) / cols)
    gap = 4
    sheet = Image.new("RGB", (cols * cell + (cols + 1) * gap, rows * cell + (rows + 1) * gap), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    font = _font(max(12, cell // 11))
    for i, (label, im) in enumerate(items):
        x = gap + (i % cols) * (cell + gap)
        y = gap + (i // cols) * (cell + gap)
        if im is None:
            draw.rectangle([x, y, x + cell - 1, y + cell - 1], fill=(60, 60, 60))
            draw.text((x + cell // 2, y + cell // 2), "×", fill=(150, 150, 150), font=font, anchor="mm")
        else:
            t = ImageOps.contain(im, (cell, cell), Image.Resampling.LANCZOS)
            sheet.paste(t, (x + (cell - t.width) // 2, y + (cell - t.height) // 2))
        box = draw.textbbox((x + 4, y + 4), label, font=font)
        draw.rectangle([box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2], fill=(0, 0, 0))
        draw.text((x + 4, y + 4), label, fill=(255, 255, 255), font=font)
    return encode_within_budget([sheet], RESULT_BUDGET, max_side=max(sheet.size))[0]


def palette(images: list[Image.Image], k: int = 6) -> list[tuple[str, float]]:
    """Dominant colours over all images (median cut), most frequent first, with their share."""
    thumbs = [ImageOps.contain(im.convert("RGB"), (160, 160)) for im in images]
    if not thumbs:
        return []
    w = sum(t.width for t in thumbs)
    h = max(t.height for t in thumbs)
    strip = Image.new("RGB", (w, h))
    x = 0
    mask = Image.new("L", (w, h), 0)
    for t in thumbs:
        strip.paste(t, (x, 0))
        mask.paste(255, (x, 0, x + t.width, t.height))
        x += t.width
    q = strip.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts: dict[int, int] = {}
    for idx, m in zip(q.tobytes(), mask.tobytes()):
        if m:
            counts[idx] = counts.get(idx, 0) + 1
    total = sum(counts.values())
    merged: list[list] = []  # median cut splits near-identical shades (e.g. black borders); fold them together
    for idx, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        rgb = tuple(pal[idx * 3: idx * 3 + 3])
        near = next((m for m in merged if math.dist(m[0], rgb) < 18), None)
        if near:
            near[1] += n
        else:
            merged.append([rgb, n])
    merged.sort(key=lambda m: -m[1])
    return [("#{:02x}{:02x}{:02x}".format(*rgb), n / total) for rgb, n in merged]


def _rgb(hexs: str) -> tuple[int, int, int]:
    return tuple(int(hexs[i:i + 2], 16) for i in (1, 3, 5))


def palette_distance(a: list[tuple[str, float]], b: list[tuple[str, float]]) -> float:
    """Weighted nearest-colour distance (0 = identical, ~441 = black vs white)."""
    if not a or not b:
        return 999.0

    def one_way(x, y):
        return sum(share * min(math.dist(_rgb(h), _rgb(h2)) for h2, _ in y) for h, share in x)
    return (one_way(a, b) + one_way(b, a)) / 2


def swatch(pal: list[tuple[str, float]], width: int = 720, height: int = 120) -> bytes:
    im = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    font = _font(14)
    x = 0.0
    for i, (hexs, share) in enumerate(pal):
        w = width * share if i < len(pal) - 1 else width - x
        draw.rectangle([int(x), 0, int(x + w), height], fill=_rgb(hexs))
        if w > 60:
            r, g, b = _rgb(hexs)
            fg = (0, 0, 0) if (r * 299 + g * 587 + b * 114) / 1000 > 140 else (255, 255, 255)
            draw.text((int(x) + 6, height - 22), hexs, fill=fg, font=font)
        x += w
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def fit(im: Image.Image, max_side: int, quality: int = 85) -> bytes:
    if max(im.size) > max_side:
        im = ImageOps.contain(im, (max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def encode_within_budget(ims: list[Image.Image], budget: int = RESULT_BUDGET, max_side: int = 1600) -> list[bytes]:
    """JPEG-encode all images so that together they stay under `budget` bytes, shrinking step by step."""
    side, quality = max_side, 85
    while True:
        out = [fit(im, side, quality) for im in ims]
        if sum(len(b) for b in out) <= budget or side <= 200:
            return out
        if quality > 65:
            quality -= 10
        else:
            side = int(side * 0.8)
