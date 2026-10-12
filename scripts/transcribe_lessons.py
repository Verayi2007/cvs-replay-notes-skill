"""Local ASR transcription for CVS replays when platform AI data is off.

Some teaching classes never had the platform's AI features enabled
(course/ai/getAiFunctionShow reports all flags as 0), so there is no
summary/mindmap/transcript to export. This script provides the fallback
pipeline: extract 16 kHz mono audio with ffmpeg -> loudness check (a
silent classroom track is detected and skipped) -> faster-whisper
transcription with timestamps -> .transcript.txt / .transcript.json.

Sources may be local audio/video files or direct media URLs (the MP4
links returned by course_vod_urls_new are served without extra auth).
Note: viewNum=1 streams are usually screen-only with NO audio track;
the audio lives on the viewNum=5 (aac) or viewNum=3 (pcm_alaw) streams.

Usage:
  python scripts/transcribe_lessons.py lesson_a.mp4 lesson_b.mp4 \
      --model medium \
      --prompt "这是一节大学C++编程课录音，讲函数、变量、循环、编译型语言。"

Hugging Face access is defaulted to the hf-mirror.com endpoint with the
Xet protocol disabled (works behind CN networks). Override by exporting
your own HF_ENDPOINT / HF_HUB_DISABLE_XET before running.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# Mirror defaults must be set before huggingface_hub is imported.
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

SILENCE_MEAN_DB = -55.0
WAV_SUFFIX = ".16k.wav"


def run_ffmpeg(args: list) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def probe_mean_volume_db(path: str) -> float:
    proc = subprocess.run(
        ["ffmpeg", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    for line in proc.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split("mean_volume:")[1].replace("dB", "").strip())
    return -120.0


def safe_stem(source: str) -> str:
    stem = re.sub(r"[\\/:*?\"<>|=&]+", "_", Path(source).stem)
    return stem[:80] or "audio"


def ensure_wav(source: str, workdir: Path) -> Path:
    wav = workdir / f"{safe_stem(source)}{WAV_SUFFIX}"
    if wav.exists() and wav.stat().st_size > 100_000:
        return wav
    workdir.mkdir(parents=True, exist_ok=True)
    print(f"extracting audio: {source}", flush=True)
    run_ffmpeg(["-i", source, "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    return wav


def transcribe(wav: Path, args: argparse.Namespace) -> None:
    from faster_whisper import WhisperModel

    stem = wav.name[: -len(WAV_SUFFIX)]
    out_json = wav.parent / f"{stem}.transcript.json"
    out_txt = wav.parent / f"{stem}.transcript.txt"
    if out_json.exists():
        print(f"skip {wav.name}: {out_json.name} exists", flush=True)
        return

    mean_db = probe_mean_volume_db(str(wav))
    if mean_db < SILENCE_MEAN_DB:
        print(
            f"SKIP {wav.name}: track is effectively silent (mean {mean_db:.1f} dB "
            f"< {SILENCE_MEAN_DB}); no recoverable speech. Recordings with only a noise "
            "floor cannot be fixed by gain.",
            flush=True,
        )
        (wav.parent / f"{stem}.SILENT.txt").write_text(f"mean_volume {mean_db} dB\n", encoding="utf-8")
        return

    print(f"loading whisper '{args.model}' on {args.device} ({args.compute}) ...", flush=True)
    cpu_threads = int(os.environ.get("WHISPER_CPU_THREADS") or 8)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute, cpu_threads=cpu_threads)
    started = time.time()
    segments_iter, info = model.transcribe(
        str(wav),
        language=args.lang,
        beam_size=int(os.environ.get("WHISPER_BEAM", "1")),
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt=args.prompt or None,
    )
    segments: list = []
    written = 0
    with out_txt.open("w", encoding="utf-8") as handle:
        for seg in segments_iter:
            text = seg.text.strip()
            if not text:
                continue
            segments.append({"start": round(seg.start, 1), "end": round(seg.end, 1), "text": text})
            handle.write(f"[{int(seg.start) // 60:02d}:{int(seg.start) % 60:02d}] {text}\n")
            written += 1
            if written % 20 == 0:
                handle.flush()
                print(
                    f"  {wav.name}: {written} segments, at {int(seg.start) // 60} min "
                    f"({time.time() - started:.0f}s)",
                    flush=True,
                )
    if not segments:
        # 有底噪但静音阈值没拦住、VAD 又筛不出语音的轨道
        (wav.parent / f"{stem}.SILENT.txt").write_text(
            "no speech segments detected after transcription (noise floor passed the "
            "volume check but VAD found no speech)\n", encoding="utf-8")
        print(f"NO-SPEECH {stem}: 0 segments; track has no usable speech", flush=True)
        return
    out_json.write_text(json.dumps(segments, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"DONE {wav.name}: {written} segments, {info.duration / 60:.0f} min audio, "
        f"took {(time.time() - started) / 60:.1f} min",
        flush=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract audio and transcribe with local faster-whisper.")
    parser.add_argument("sources", nargs="+", help="Local audio/video files or direct media URLs")
    parser.add_argument("--model", default=os.environ.get("WHISPER_MODEL", "medium"), help="faster-whisper model size (default: medium)")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--compute", default="int8")
    parser.add_argument("--lang", default="zh")
    parser.add_argument("--prompt", default="", help="initial_prompt: course name + terminology; fixes systematic mishears")
    parser.add_argument("--workdir", default="./transcribe_work", help="Where extracted .wav files go")
    parser.add_argument("--extract-only", action="store_true")
    args = parser.parse_args()

    try:
        from faster_whisper import WhisperModel  # noqa: F401
    except ImportError:
        print("Missing dependency: pip install faster-whisper (and ensure ffmpeg is on PATH)", file=sys.stderr)
        return 1

    workdir = Path(args.workdir).resolve()
    for source in args.sources:
        wav = ensure_wav(source, workdir)
        if args.extract_only:
            continue
        transcribe(wav, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
