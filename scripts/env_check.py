"""Environment doctor for the CVS replay pipeline.

Checks everything the pipeline needs, prints a plain-language report and
copy-paste install commands for anything missing. Run before first use:

  python scripts/env_check.py            # report only
  python scripts/env_check.py --fix      # also pip-install missing python packages

Nothing here requires admin rights; ffmpeg and Chrome are the only
system-level tools and their install commands are printed for you.
"""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import urllib.request

OK, MISSING, OPTIONAL_FAIL = "[OK]  ", "[MISS]", "[opt ]"

results: list = []


def check(name: str, ok: bool, install: str = "", required: bool = True, note: str = "") -> bool:
    tag = OK if ok else (MISSING if required else (OK if ok else OPTIONAL_FAIL))
    line = f"{tag} {name}"
    if note:
        line += f" — {note}"
    print(line)
    if not ok:
        results.append((name, install, required))
    return ok


def pip_present(pkg: str) -> bool:
    return importlib.util.find_spec(pkg) is not None


def main() -> int:
    print(f"== 环境体检（{platform.system()} / Python {platform.python_version()}）==\n")

    # 1. Python version
    check("Python >= 3.9", sys.version_info >= (3, 9),
          "请从 python.org 安装 3.10+ 并勾选 Add to PATH")

    # 2. ffmpeg (system)
    has_ffmpeg = shutil.which("ffmpeg") is not None
    check("ffmpeg（抽音频/探测媒体）", has_ffmpeg,
          "Windows: winget install Gyan.FFmpeg   或 https://www.gyan.dev/ffmpeg/builds/\n"
          "         macOS: brew install ffmpeg    Linux: sudo apt install ffmpeg")

    # 3. Chrome / Edge (controlled browser)
    chrome = any(shutil.which(p) for p in ("chrome", "google-chrome")) or any(
        os.path.exists(p)
        for p in (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        )
    )
    edge = os.path.exists(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    check("Chrome 或 Edge（受控浏览器）", chrome or edge,
          "安装任意一个即可：https://www.google.com/chrome/", note="Edge 也可自动识别")

    # 4. python packages
    check("pip 包 websocket-client（CDP 控制）", pip_present("websocket"),
          "pip install websocket-client")
    check("pip 包 faster-whisper（本地转写）", pip_present("faster_whisper"),
          "pip install faster-whisper        # 约 100MB，含 CPU 推理\n"
          "         # 不想装本地转写？改用百炼云转写：见下一条 DASHSCOPE_API_KEY",
          required=False)
    has_dash_key = bool(os.environ.get("DASHSCOPE_API_KEY"))
    check("DASHSCOPE_API_KEY（可选：百炼云转写）", has_dash_key,
          "export DASHSCOPE_API_KEY=sk-xxx   # 开通：bailian.console.aliyun.com\n"
          "         # 仅当本机不装 faster-whisper 时才需要",
          required=False)
    if not pip_present("faster_whisper") and not has_dash_key:
        print("       ⚠️ 本地转写与云转写都不可用：至少二选一（推荐本地，免费且不限时长）")

    # 5. network
    net = False
    try:
        urllib.request.urlopen("https://cvs.seu.edu.cn/", timeout=8)
        net = True
    except Exception:
        try:
            net = urllib.request.urlopen("https://www.baidu.com", timeout=6) is not None
            print(f"{OPTIONAL_FAIL} 校园网/CVS 直连 — 不通但公网正常；校外需先启动 aTrust 校园网客户端")
            net = "vpn"
        except Exception:
            net = False
    if net is True:
        print(f"{OK}     CVS 可达（校园网或已连 aTrust）")
    elif net is False:
        check("网络可达 cvs.seu.edu.cn", False,
              "连上校园网，或启动 aTrust（Windows: C:\\Program Files (x86)\\Sangfor\\aTrust\\aTrustTray\\aTrustTray.exe）后重试")

    # 6. disk
    free_gb = 0
    for p in (os.getcwd().split(os.sep)[0] + os.sep, "C:\\", "/"):
        try:
            import shutil as _sh
            free_gb = _sh.disk_usage(p).free / 2**30
            break
        except Exception:
            continue
    print(f"{'[OK]  ' if free_gb > 5 else '[MISS]'} 磁盘剩余空间 {free_gb:.0f} GB"
          + ("" if free_gb > 5 else " — 每节课约 1.5GB 视频 + 90MB 音频，建议 >20GB"))

    # summary
    required_missing = [r for r in results if r[2]]
    optional_missing = [r for r in results if not r[2]]
    print("\n== 结论 ==")
    if not required_missing:
        print("✅ 必需项齐全，可以直接运行：python scripts/cvs_pipeline.py --url \"<回放链接>\" -o 输出目录")
    else:
        print("❌ 还缺以下必需项，复制执行：")
        for name, install, _ in required_missing:
            print(f"   {name}:\n      {install}")
    if optional_missing:
        print("可选增强（不装也能跑）：")
        for name, install, _ in optional_missing:
            print(f"   {name}: {install.splitlines()[0]}")
    if "--fix" in sys.argv:
        missing_pkgs = []
        if not pip_present("websocket"):
            missing_pkgs.append("websocket-client")
        if not pip_present("faster_whisper") and not has_dash_key:
            missing_pkgs.append("faster-whisper")
        if missing_pkgs:
            print(f"\n--fix: pip install {' '.join(missing_pkgs)}")
            subprocess.run([sys.executable, "-m", "pip", "install", *missing_pkgs])
    return 0 if not required_missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
