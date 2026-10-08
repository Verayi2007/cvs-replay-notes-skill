"""CAS auto-login for CVS (SEU unified identity authentication).

Opens the CVS app in the controlled Chrome session; when the authserver
login form appears, fills credentials from auth.json and submits. Raises
LoginError with a human-readable reason when it cannot (e.g. captcha).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict

sys.path.insert(0, str(Path(__file__).resolve().parent))

AUTH_PATH = Path(__file__).resolve().parent / "auth.json"
APP_URL = "https://cvs.seu.edu.cn/jy-application-resourcemanage-ui/"
CAPTCHA_SELECTORS = ["#capImg", "#captchaImg", "#captchaContent", "img[src*='captcha']"]


class LoginError(RuntimeError):
    pass


def _load_auth() -> Dict[str, Any]:
    if not AUTH_PATH.exists():
        raise LoginError(f"auth.json not found at {AUTH_PATH}")
    auth = json.loads(AUTH_PATH.read_text(encoding="utf-8"))
    if not auth.get("cas_user") or not auth.get("cas_password"):
        raise LoginError("auth.json is missing cas_user/cas_password")
    return auth


def _eval(cdp, expression: str, timeout: int = 15) -> Any:
    from cvs_weekly_notes_exporter import CDPClient  # noqa: F401  (typing only)

    result = cdp.send("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True}, timeout=timeout)
    return (result.get("result") or {}).get("value")


def fill_and_submit(cdp, auth: Dict[str, str], timeout: float = 60) -> bool:
    """Fill the authserver login form if present; return True once back on cvs.seu.edu.cn."""
    script = """
((user, pass) => {
  const u = document.querySelector('#username');
  const p = document.querySelector('#password');
  if (!u || !p) return {form: false};
  const captcha = %s;
  if (captcha) return {form: true, captcha: true};
  const set = (el, v) => {
    el.value = v;
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
  };
  set(u, user); set(p, pass);
  const btn = document.querySelector('#idchecklogin') || document.querySelector('button[type=submit]') || document.querySelector('#login_submit') || document.querySelector('input[type=submit]');
  if (!btn) return {form: true, noButton: true};
  btn.click();
  return {form: true, submitted: true};
})
""" % json.dumps(" OR ".join(f"!!document.querySelector({json.dumps(s)})" for s in CAPTCHA_SELECTORS))

    deadline = time.time() + timeout
    while time.time() < deadline:
        state = _eval(cdp, f"({script})({json.dumps(auth['cas_user'])}, {json.dumps(auth['cas_password'])})")
        if isinstance(state, dict):
            if state.get("captcha"):
                raise LoginError("统一身份认证出现了验证码，自动登录无法完成，需要人工登录一次。")
            if state.get("submitted"):
                break
        time.sleep(3)
    else:
        return False

    deadline = time.time() + 60
    while time.time() < deadline:
        host = _eval(cdp, "location.host") or ""
        if "cvs.seu.edu.cn" in host:
            time.sleep(5)  # let the SPA exchange the token
            return True
        time.sleep(3)
    return False


def ensure_logged_in(cdp, api_base: str, tecl_id: str) -> None:
    """Check auth by listing the course; auto-login once if the session died."""
    from cvs_weekly_notes_exporter import cdp_fetch_json, subject_list_url

    def try_list() -> bool:
        try:
            cdp_fetch_json(cdp, subject_list_url(api_base, tecl_id), timeout=15)
            return True
        except Exception:
            return False

    if try_list():
        return
    _eval(cdp, f"location.href = {json.dumps(APP_URL)}")
    time.sleep(8)
    if not try_list():
        if not fill_and_submit(cdp, _load_auth()):
            raise LoginError("自动登录未完成（超时或跳转失败），本轮跳过，下轮重试。")
        if not try_list():
            raise LoginError("登录后仍无法访问课程接口，可能需要人工检查账号状态。")
