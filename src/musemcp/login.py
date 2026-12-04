"""One-time Pinterest login: opens a real Chrome window, you log in by hand, the session cookies are stored for
muse-mcp (no password ever touches this code). Run: uv run --extra login muse-mcp-login"""
import argparse
import json
import os
import sys
import tempfile
import time

from .sources.pinterest import COOKIE_FILE


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=int, default=300, help="seconds to wait for the login (default 300)")
    ap.add_argument("--headless", action="store_true", help=argparse.SUPPRESS)  # tests only
    args = ap.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright missing: uv run --extra login muse-mcp-login", file=sys.stderr)
        return 2

    tmp_root = os.environ.get("TMPDIR") or None
    with tempfile.TemporaryDirectory(prefix="muse-login-", dir=tmp_root) as profile, sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(profile, channel="chrome", headless=args.headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.pinterest.com/login/")
        print(f"Log in to Pinterest in the browser window (waiting up to {args.timeout}s) …")
        deadline = time.monotonic() + args.timeout
        cookies = []
        while time.monotonic() < deadline:
            cookies = [c for c in ctx.cookies() if "pinterest." in c["domain"]]
            if any(c["name"] == "_auth" and c["value"] == "1" for c in cookies):
                break
            time.sleep(1)
        else:
            ctx.close()
            print("No login detected, nothing saved.", file=sys.stderr)
            return 1
        page.wait_for_timeout(2000)  # let Pinterest finish setting session cookies
        cookies = [c for c in ctx.cookies() if "pinterest." in c["domain"]]
        username = None
        try:
            username = page.evaluate("""async () => {
                const r = await fetch('/resource/UserSettingsResource/get/?data=' +
                    encodeURIComponent(JSON.stringify({options: {}, context: {}})),
                    {headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}});
                return (await r.json()).resource_response.data.username; }""")
        except Exception:  # noqa: BLE001 - username is a convenience only
            pass
        ctx.close()

    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(COOKIE_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cookies, f)
    print(f"Saved {len(cookies)} Pinterest cookies to {COOKIE_FILE} (mode 600).")
    if username:
        print(f"Logged in as {username}. Set PINTEREST_USERNAME={username} for pinterest_boards without argument.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
