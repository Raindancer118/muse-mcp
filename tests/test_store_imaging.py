import io
import random

from PIL import Image, ImageDraw

from musemcp import imaging
from musemcp.models import Hit
from musemcp.store import Store


def _img(color, size=(300, 200), stripe=None):
    im = Image.new("RGB", size, color)
    if stripe:
        ImageDraw.Draw(im).rectangle([0, 0, size[0] // 2, size[1]], fill=stripe)
    return im


def test_store_ids_prefix_and_lookup():
    s = Store(cap=3)
    a = s.add(Hit(source="pinterest", title="a", image_url="u1", kind="pinterest"))
    b = s.add(Hit(source="openverse", title="b", image_url="u2", kind="free"))
    c = s.add(Hit(source="bing", title="c", image_url="u3", kind="web"))
    assert a.startswith("p") and b.startswith("f") and c.startswith("w")
    assert s.get(b).title == "b"
    s.add(Hit(source="bing", title="d", image_url="u4", kind="web"))
    assert s.get(a) is None  # evicted (LRU cap 3)
    assert s.get("nope") is None


def test_store_same_url_returns_same_id():
    s = Store()
    a = s.add(Hit(source="x", title="a", image_url="https://same"))
    again = Hit(source="y", title="b", image_url="https://same")
    assert s.add(again) == a and again.id == a and s.get(a) is again


def test_dhash_similar_and_different():
    a = imaging.dhash(_img("white", stripe="black"))
    b = imaging.dhash(_img("white", (600, 400), stripe="black"))  # same picture, other size
    rnd = random.Random(1)
    noise = Image.frombytes("L", (90, 80), bytes(rnd.randrange(256) for _ in range(90 * 80))).convert("RGB")
    assert imaging.hamming(a, b) <= 4
    assert imaging.hamming(a, imaging.dhash(noise)) > 12


def test_contact_sheet_is_jpeg_with_grid():
    items = [(f"f{i}", _img((i * 40, 100, 200))) for i in range(7)] + [("f8", None)]
    data = imaging.contact_sheet(items, cell=160)
    im = Image.open(io.BytesIO(data))
    assert im.format == "JPEG"
    assert im.width <= 1600 and im.height > 160  # several rows


def test_palette_finds_dominant_colors():
    pal = imaging.palette([_img((255, 0, 0), stripe=(0, 0, 255))], k=4)
    hexes = [h for h, _ in pal]
    assert any(h.lower() in ("#ff0000", "#fe0000") for h in hexes)
    assert abs(sum(share for _, share in pal) - 1.0) < 0.01
    sw = Image.open(io.BytesIO(imaging.swatch(pal)))
    assert sw.width > 0


def test_fit_limits_size():
    out = Image.open(io.BytesIO(imaging.fit(_img("red", (3000, 1000)), 1024)))
    assert max(out.size) == 1024


def test_palette_distance():
    red = imaging.palette([_img((250, 10, 10))], k=2)
    red2 = imaging.palette([_img((240, 20, 20))], k=2)
    blue = imaging.palette([_img((10, 10, 250))], k=2)
    assert imaging.palette_distance(red, red2) < imaging.palette_distance(red, blue)


def test_palette_merges_near_identical_shades():
    im = Image.new("RGB", (200, 100), (0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 99, 99], fill=(3, 1, 2))
    ImageDraw.Draw(im).rectangle([150, 0, 199, 99], fill=(240, 240, 240))
    pal = imaging.palette([im], k=6)
    assert len(pal) == 2 and pal[0][1] > 0.7
