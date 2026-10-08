"""One-time manual login: opens CVS in a visible browser and waits until
the user is logged in (used as the guided first step before any crawling).

  python scripts/login_once.py                # waits up to 5 minutes
  python scripts/login_once.py --timeout 600

If auth.json exists with credentials, the CAS form is auto-filled first;
otherwise the user logs in by hand. Exits 0 once /authority/me succeeds.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cas_login import _eval, fill_and_submit, _load_auth  # noqa: E402
from cvs_weekly_notes_exporter import CDPClient, ChromeRunner, cdp_fetch_json  # noqa: E402

APP_URL = "https://cvs.seu.edu.cn/jy-application-resourcemanage-ui/"
API_BASE = "https://cvs.seu.edu.cn/jy-application-resourcemanage/v1"


def logged_in(cdp) -> bool:
    try:
        return bool(cdp_fetch_json(cdp, f"{API_BASE}/authority/me", timeout=10).get("data"))
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Open CVS and wait for a successful login.")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--user-data-dir", default=str(HERE / ".cvs-chrome-profile"))
    parser.add_argument("--port", type=int, default=9230)
    parser.add_argument("--chrome-path")
    args = parser.parse_args()

    chrome = ChromeRunner(chrome_path=args.chrome_path,
                          user_data_dir=Path(args.user_data_dir).resolve(),
                          port=args.port, headless=False)
    cdp = None
    try:
        chrome.start()
        cdp = CDPClient(chrome.new_page_websocket_url())
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        cdp.send("Page.navigate", {"url": APP_URL}, timeout=15)
        time.sleep(6)
        if logged_in(cdp):
            print("已经处于登录状态，无需操作。")
            return 0
        try:
            if fill_and_submit(cdp, _load_auth(), timeout=20):
                if logged_in(cdp):
                    print("自动登录成功。")
                    return 0
        except Exception:
            pass  # no auth.json / captcha -> fall back to manual
        print("请在打开的浏览器窗口中完成登录（统一身份认证）…", flush=True)
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            if logged_in(cdp):
                print("登录成功，可以开始爬取了。")
                return 0
            time.sleep(3)
        print("超时：未检测到登录成功。请重试或延长 --timeout。", file=sys.stderr)
        return 2
    finally:
        if cdp:
            cdp.close()
        chrome.stop()


if __name__ == "__main__":
    raise SystemExit(main())
