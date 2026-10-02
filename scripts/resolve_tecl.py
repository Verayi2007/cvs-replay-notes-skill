"""Resolve the real teclId behind a CVS play-center link.

New CVS share links carry an encrypted blob instead of a plain teclId
(`#/play-center?mko2GS...`), which the exporter cannot read directly.
This script opens the link in a visible Chrome window (log in manually
if prompted) and captures the teclId that the page itself sends to the
backend (e.g. `course-role-permission/teaching-class/resources?teclId=...`).

Usage:
  python scripts/resolve_tecl.py "https://cvs.seu.edu.cn/...#/play-center?mko2GS..."
  # prints the teclId and also writes it to ./tecl_id.txt

Then run the exporter with the resolved id:
  python scripts/cvs_weekly_notes_exporter.py "https://cvs.seu.edu.cn/.../#/play-center?teclId=<ID>" --weeks all
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cvs_weekly_notes_exporter import CDPClient, ChromeRunner, parse_url_params  # noqa: E402

TECL_RE = re.compile(r"[?&](?:teclIds|teclId)=(\d+)")


def capture_tecl(cdp: CDPClient, seconds: float) -> str:
    deadline = time.time() + seconds
    while time.time() < deadline:
        cdp.ws.settimeout(max(0.1, min(1.0, deadline - time.time())))
        try:
            message = json.loads(cdp.ws.recv())
        except Exception:
            continue
        if message.get("method") != "Network.requestWillBeSent":
            continue
        request = (message.get("params") or {}).get("request") or {}
        blob = f"{request.get('url', '')} {request.get('postData', '')}"
        match = TECL_RE.search(blob)
        if match:
            return match.group(1)
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture the real teclId behind an encrypted CVS share link.")
    parser.add_argument("url", help="CVS play-center URL (plain teclId or encrypted share blob)")
    parser.add_argument("--timeout", type=int, default=600, help="Seconds to wait for manual login + first page requests")
    parser.add_argument("--user-data-dir", default="./.cvs-chrome-profile")
    parser.add_argument("--chrome-path")
    parser.add_argument("--port", type=int, default=9230)
    parser.add_argument("--headless", action="store_true", help="Only works when the profile is already logged in")
    args = parser.parse_args()

    known = parse_url_params(args.url).get("teclId")
    if known:
        print(known)
        Path("tecl_id.txt").write_text(known, encoding="utf-8")
        return 0

    chrome = ChromeRunner(
        chrome_path=args.chrome_path,
        user_data_dir=Path(args.user_data_dir).resolve(),
        port=args.port,
        headless=args.headless,
    )
    cdp = None
    try:
        chrome.start()
        cdp = CDPClient(chrome.new_page_websocket_url())
        cdp.send("Page.enable")
        cdp.send("Network.enable")
        print("Opening page; log in manually if prompted...", flush=True)
        cdp.send("Page.navigate", {"url": args.url}, timeout=15)
        tecl = capture_tecl(cdp, args.timeout)
        if not tecl:
            print("Timed out: no request carrying teclId was observed.", file=sys.stderr)
            return 2
        print(tecl)
        Path("tecl_id.txt").write_text(tecl, encoding="utf-8")
        return 0
    finally:
        if cdp:
            cdp.close()
        chrome.stop()


if __name__ == "__main__":
    raise SystemExit(main())
