from musemcp.licenses import classify
from musemcp.models import Hit
from musemcp.server import _line


def test_line_is_single_line_and_starts_with_id():
    h = Hit(source="europeana", title='Lysekil.\nVid "Stångehuvud" i storm\n26/7', media_url="u", creator="Hallgren,\n Hugo",
            license=classify("pdm"), kind="free", id="f5")
    line = _line(h)
    assert "\n" not in line and line.startswith("f5 · Lysekil. Vid")
    assert "Hallgren, Hugo" in line
