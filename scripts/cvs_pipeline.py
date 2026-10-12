"""Unified CVS replay pipeline — the one command that does everything.

  Step 1  parse the play-center URL (plain teclId or encrypted share blob)
  Step 2  per lesson: platform AI subtitles if enabled, else download the
          audio-bearing stream, extract audio, silence-check, transcribe
  Step 3  write a data package the agent turns into 3-part study notes

Usage:
  python scripts/env_check.py                       # first: doctor
  python scripts/cvs_pipeline.py --url "<回放链接>" -o "E:/我的笔记/高数" --weeks all
  python scripts/cvs_pipeline.py --url "<回放链接>" --engine bailian   # 云转写（需 DASHSCOPE_API_KEY）
  python scripts/cvs_pipeline.py --url "<回放链接>" --list             # 只看有哪些课

Outputs (under -o, default ./output):
  <out>/回放媒体/   video + wav + transcript files
  <out>/ai_data/    platform AI subtitle/summary JSON (when enabled)
  <out>/package_summary.json   what happened per lesson; the agent reads
                    this plus transcripts/ai_data to write 课程笔记.md
"""
from __future__ import annotations

import argparse as _ap
import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cas_login import LoginError, ensure_logged_in  # noqa: E402
from cvs_weekly_notes_exporter import (  # noqa: E402
    CDPClient,
    ChromeRunner,
    cdp_fetch_json,
    endpoint_map,
    parse_url_params,
    parse_weeks,
    subject_list_url,
)
from transcribe_lessons import WAV_SUFFIX, ensure_wav, probe_mean_volume_db  # noqa: E402

API_BASE = "https://cvs.seu.edu.cn/jy-application-resourcemanage/v1"
TECL_RE = re.compile(r"[?&](?:teclIds|teclId)=(\d+)")
SILENCE_MEAN_DB = -55.0
# statuses that mean "done, never revisit"; transient failures retry next run
FINAL_STATUSES = {"transcribed", "ai-subtitles", "silent", "no-audio-view", "no-content"}


def is_final(entry) -> bool:
    return isinstance(entry, dict) and entry.get("status") in FINAL_STATUSES


def acquire_lock(here: Path) -> bool:
    lock = here / "pipeline.lock"
    if lock.exists():
        try:
            old = int(lock.read_text(encoding="utf-8").strip() or 0)
        except ValueError:
            old = 0
        check = subprocess.run(["tasklist", "/FI", f"PID eq {old}", "/FI", "IMAGENAME eq python.exe"],
                               capture_output=True)
        if old and re.search(rf"python\.exe\s+{old}", (check.stdout or b"").decode("gbk", errors="ignore")):
            print(f"another pipeline instance is running (pid {old}); exit.", flush=True)
            return False
    lock.write_text(str(__import__("os").getpid()), encoding="utf-8")
    return True


def release_lock(here: Path) -> None:
    import os
    lock = here / "pipeline.lock"
    try:
        if lock.exists() and lock.read_text(encoding="utf-8").strip() == str(os.getpid()):
            lock.unlink()
    except OSError:
        pass


def capture_tecl_from_events(cdp, seconds: float) -> str:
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


def resolve_tecl(cdp, url: str, login_timeout: int, wait: float) -> str:
    tecl = parse_url_params(url).get("teclId")
    cdp.send("Page.navigate", {"url": url}, timeout=15)
    if tecl:
        time.sleep(wait)
        return tecl
    print("URL 无明文 teclId（加密分享链接）——从页面自身请求中捕获…", flush=True)
    tecl = capture_tecl_from_events(cdp, wait + login_timeout + 30)
    if not tecl:
        raise RuntimeError("未能捕获 teclId：请先人工登录一次并确认回放列表能打开，再重试。")
    print(f"captured teclId={tecl}", flush=True)
    time.sleep(3)
    return tecl


def curl_download(url: str, dest: Path, tries: int = 8) -> bool:
    head = subprocess.run(["curl", "-sI", "--max-time", "20", url], capture_output=True, text=True).stdout
    expect = None
    for line in head.splitlines():
        if line.lower().startswith("content-length:"):
            try:
                expect = int(line.split(":", 1)[1].strip())
            except ValueError:
                pass
    for attempt in range(1, tries + 1):
        cur = dest.stat().st_size if dest.exists() else 0
        if expect and cur == expect:
            return True
        if expect and cur > expect:
            # 服务器忽略断点续传时会追加重复数据，文件已损坏：删掉从头来
            print(f"    oversize ({cur} > {expect}), corrupt file removed", flush=True)
            dest.unlink(missing_ok=True)
            cur = 0
        print(f"    download {attempt}: {cur}/{expect}", flush=True)
        subprocess.run(["curl", "-sS", "-L", "-C", "-", "--max-time", "5400", "-o", str(dest), url],
                       capture_output=True)
    cur = dest.stat().st_size if dest.exists() else 0
    return bool(expect and cur == expect)


def pick_audio_view(urls_payload: dict):
    views = ((urls_payload.get("data") or {}).get("courseVodViewList")) or []
    for wanted in (5, 3):  # 5=aac 课堂混音, 3=pcm_alaw; viewNum 1 是无声录屏
        for v in views:
            if v.get("viewNum") == wanted and v.get("url"):
                return v
    return None


def lesson_name(record: dict) -> str:
    date = str(record.get("courBeginTime") or "")[:10]
    return f"{date}_第{record.get('letiNumber') or '?'}节_{record.get('id')}"


def save_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")


def ai_enabled(cdp, course_id: int) -> bool:
    try:
        show = (cdp_fetch_json(cdp, f"{API_BASE}/course/ai/getAiFunctionShow",
                               method="POST", body={"courseId": course_id}).get("data")) or {}
    except Exception:
        return True  # 探测失败时按"有 AI 数据"处理，让后续接口自己说话
    return any(bool(v) for v in show.values())


def fetch_ai_data(cdp, course_id: int, out_dir: Path) -> dict:
    data = {}
    for name, endpoint in endpoint_map(API_BASE, course_id).items():
        try:
            payload = cdp_fetch_json(cdp, endpoint)
            save_json(out_dir / f"{course_id}_{name}.json", payload)
            data[name] = "saved"
        except Exception as exc:
            data[name] = f"failed: {str(exc)[:120]}"
    return data


def transcribe_bailian(wav: Path, prompt: str) -> Path:
    """Cloud ASR via DashScope qwen3-asr-flash; chunks long audio with ffmpeg."""
    import os
    if not os.environ.get("DASHSCOPE_API_KEY"):
        raise RuntimeError("未设置 DASHSCOPE_API_KEY（bailian.cloud.aliyun.com 开通后 export 即可）")
    try:
        import dashscope  # noqa
    except ImportError:
        raise RuntimeError("缺少 dashscope SDK：pip install dashscope")
    import dashscope
    from dashscope.audio.asr import Recognition  # noqa: F401  (availability probe)

    seg_dir = wav.parent / (wav.stem + "_chunks")
    seg_dir.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-f", "segment", "-segment_time", "300", "-c", "copy",
                    str(seg_dir / "chunk_%03d.wav")], check=True)
    chunks = sorted(seg_dir.glob("chunk_*.wav"))
    out_txt = wav.parent / (wav.stem[: -len(WAV_SUFFIX)] + ".transcript.txt")
    out_json = wav.parent / (wav.stem[: -len(WAV_SUFFIX)] + ".transcript.json")
    segments = []
    with out_txt.open("w", encoding="utf-8") as f:
        for idx, chunk in enumerate(chunks):
            offset = idx * 300
            resp = dashscope.MultiModalConversation.call(
                model="qwen3-asr-flash",
                messages=[{"role": "user", "content": [
                    {"audio": f"file://{chunk.resolve()}"},
                    {"text": prompt or "转写这段课堂录音。"}]}],
                audio_sr=16000,
            )
            text = (resp.output.choices[0].message.content[0]["text"]
                    if resp.status_code == 200 and resp.output else "")
            for line in [t for t in text.splitlines() if t.strip()]:
                segments.append({"start": offset, "end": offset, "text": line.strip()})
                f.write(f"[{offset // 60:02d}:00] {line.strip()}\n")
            f.flush()
            print(f"    bailian chunk {idx + 1}/{len(chunks)} ok={resp.status_code}", flush=True)
    out_json.write_text(json.dumps(segments, ensure_ascii=False, indent=1), encoding="utf-8")
    return out_json


def main() -> int:
    parser = argparse.ArgumentParser(description="CVS 回放一条龙：解析链接 → 字幕/转写 → 生成笔记数据包")
    parser.add_argument("--url", help="CVS play-center 链接（明文 teclId 或加密分享链接均可）")
    parser.add_argument("-o", "--out", default="./output", help="输出目录（用户指定保存位置）")
    parser.add_argument("--weeks", default="all", help="周次：all / 1-16 / 9,11,12")
    parser.add_argument("--engine", choices=["local", "bailian"], default="local",
                        help="转写引擎：local=faster-whisper（默认），bailian=百炼云转写")
    parser.add_argument("--model", default="medium", help="whisper 模型（local 引擎）")
    parser.add_argument("--prompt", default="", help="课程术语提示词，能显著纠正领域词误听")
    parser.add_argument("--list", action="store_true", help="只列出课程与待处理课时")
    parser.add_argument("--visible", action="store_true", help="显示浏览器窗口（默认无头）")
    parser.add_argument("--login-timeout", type=int, default=300, help="等待人工登录秒数（首次使用）")
    parser.add_argument("--limit", type=int, default=0, help="本轮最多处理 N 节（0=不限）")
    parser.add_argument("--user-data-dir", default=str(HERE / ".cvs-chrome-profile"))
    parser.add_argument("--port", type=int, default=9230)
    args = parser.parse_args()

    if not args.url:
        parser.error("需要 --url；先跑 python scripts/env_check.py 检查环境")

    out_dir = Path(args.out).resolve()
    media_dir = out_dir / "回放媒体"
    ai_dir = out_dir / "ai_data"
    state_path = out_dir / ".pipeline_state.json"
    requested = parse_weeks(args.weeks)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"processed": {}}
    state.setdefault("processed", {})

    if not acquire_lock(HERE):
        return 0
    chrome = ChromeRunner(chrome_path=None, user_data_dir=Path(args.user_data_dir).resolve(),
                          port=args.port, headless=not args.visible)
    cdp = None
    summary = {"sourceUrl": args.url, "outDir": str(out_dir), "engine": args.engine,
               "generatedAt": dt.datetime.now().isoformat(timespec="seconds"), "lessons": []}
    try:
        chrome.start()
        cdp = CDPClient(chrome.new_page_websocket_url())
        cdp.send("Page.enable")
        cdp.send("Runtime.enable")
        tecl_id = resolve_tecl(cdp, args.url, args.login_timeout, 10)
        try:
            ensure_logged_in(cdp, API_BASE, tecl_id)
        except LoginError as exc:
            print(f"登录失败：{exc}", flush=True)
            summary["error"] = str(exc)
            save_json(out_dir / "package_summary.json", summary)
            return 2

        subject = cdp_fetch_json(cdp, subject_list_url(API_BASE, tecl_id))
        records = ((subject.get("data") or {}).get("records")) or []
        print(f"课程：{records[0].get('subjName') if records else '?'} "
              f"教师：{'，'.join(records[0].get('teacNames') or []) if records else '?'}", flush=True)
        available = sorted((r for r in records if r.get("vodStatus") == 5),
                           key=lambda r: r.get("courBeginTime") or "")
        if requested is not None:
            available = [r for r in available
                         if int(r.get("weekNo") or r.get("weekNumber") or -1) in requested]
        pending = [r for r in available
                   if not (str(r["id"]) in state["processed"] and is_final(state["processed"][str(r["id"])]))]
        print(f"共 {len(available)} 节可用回放，待处理 {len(pending)} 节", flush=True)
        summary.update({"subject": records[0].get("subjName") if records else None,
                        "teacher": records[0].get("teacNames") if records else None,
                        "available": len(available), "pending": len(pending)})
        if args.list:
            for r in available:
                done = state["processed"].get(str(r["id"]), {}).get("status", "待处理")
                print(f"  {lesson_name(r)} week={r.get('weekNo')} [{done}]", flush=True)
            return 0

        count = 0
        for record in pending:
            if args.limit and count >= args.limit:
                print(f"已达 --limit {args.limit}，剩余下轮处理", flush=True)
                break
            lid = int(record["id"])
            label = lesson_name(record)
            week = record.get("weekNo")
            print(f"== {label} (week={week})", flush=True)
            entry = {"name": label, "week": week,
                     "at": dt.datetime.now().isoformat(timespec="seconds")}

            # --- Step 2a: platform AI data first ---
            if ai_enabled(cdp, lid):
                try:
                    entry["aiData"] = fetch_ai_data(cdp, lid, ai_dir)
                    entry["status"] = "ai-subtitles"
                    print("   平台 AI 数据已抓取（字幕/摘要）", flush=True)
                except Exception as exc:
                    entry["status"] = "ai-failed"
                    entry["error"] = str(exc)[:160]
                    print(f"   AI 接口失败：{entry['error']}", flush=True)
            else:
                # --- Step 2b: download audio-bearing stream and transcribe ---
                try:
                    urls_payload = cdp_fetch_json(cdp, f"{API_BASE}/course_vod_urls_new?courseId={lid}")
                except Exception as exc:
                    entry.update(status="urls-failed", error=str(exc)[:160])
                    print(f"   取流地址失败：{entry['error']}", flush=True)
                    state["processed"][str(lid)] = entry
                    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
                    continue
                view = pick_audio_view(urls_payload)
                if view is None:
                    entry["status"] = "no-audio-view"
                    print("   无带音轨机位（只有无声录屏），跳过", flush=True)
                else:
                    media_dir.mkdir(parents=True, exist_ok=True)
                    dest = media_dir / f"{label}.mp4"
                    if curl_download(view["url"], dest):
                        entry["media"] = str(dest)
                        try:
                            wav = ensure_wav(str(dest), media_dir)
                            mean_db = probe_mean_volume_db(str(wav))
                            if mean_db < SILENCE_MEAN_DB:
                                entry["status"] = "silent"
                                entry["meanDb"] = round(mean_db, 1)
                                print(f"   音轨静音（{mean_db:.0f} dB），无法转写，只能看录屏", flush=True)
                            else:
                                if args.engine == "bailian":
                                    tp = transcribe_bailian(wav, args.prompt)
                                else:
                                    from transcribe_lessons import transcribe
                                    transcribe(wav, _ap.Namespace(
                                        model=args.model, device="cpu", compute="int8",
                                        lang="zh", prompt=args.prompt))
                                    tp = media_dir / (wav.name[:-len(WAV_SUFFIX)] + ".transcript.json")
                                if Path(tp).exists():
                                    entry.update(status="transcribed", transcript=str(tp))
                                else:
                                    entry["status"] = "transcribe-failed"
                        except Exception as exc:
                            entry.update(status="extract-failed", error=str(exc)[:160])
                            print(f"   抽音频/转写异常：{entry['error']}", flush=True)
                    else:
                        entry["status"] = "download-failed"
                        print("   下载失败（稍后重试）", flush=True)

            print(f"   -> {entry.get('status')}", flush=True)
            state["processed"][str(lid)] = entry
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            summary["lessons"].append(entry)
            save_json(out_dir / "package_summary.json", summary)
            count += 1
        print("pipeline 完成。把本目录（含 package_summary.json / transcripts / ai_data）交给 Agent"
              " 即可按 SKILL.md 生成三段式课程笔记。", flush=True)
        return 0
    finally:
        if cdp:
            cdp.close()
        chrome.stop()
        release_lock(HERE)


if __name__ == "__main__":
    raise SystemExit(main())
