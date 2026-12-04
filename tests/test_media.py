from musemcp.net import media_ok, extension_for


def test_media_ok_by_type():
    assert media_ok("image/jpeg", "image")
    assert media_ok("audio/mpeg", "audio") and media_ok("application/ogg", "audio")
    assert media_ok("application/pdf", "pdf")
    assert media_ok("application/octet-stream", "audio") and media_ok("", "image")
    assert not media_ok("text/html; charset=utf-8", "audio")
    assert not media_ok("audio/mpeg", "image")


def test_extension_for():
    assert extension_for("https://x/a/track.MP3?dl=1", "audio/mpeg") == "mp3"
    assert extension_for("https://x/stream/", "audio/ogg") == "ogg"
    assert extension_for("https://x/file", "application/pdf") == "pdf"
    assert extension_for("https://x/file", "") == "bin"
