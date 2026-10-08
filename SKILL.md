---
name: final-exam-cram
description: Export and organize authorized CVS/东南大学课程回放学习数据 into week-by-week notes and exam-type review material. Use when the user asks for 期末速成, crawl,抓取,导出,整理,总结,押题,按题型整理考点, or复盘 CVS course replay pages, especially URLs under cvs.seu.edu.cn play-center; includes the safe browser-login/CDP workflow, encrypted share-link teclId resolution, AI-availability gating, exact AI-summary/transcript APIs, a local faster-whisper ASR fallback for courses without platform AI data, compliance boundaries, and note-generation steps.
---

# 期末速成

Use this skill to turn an authorized CVS course replay page into usable week-by-week course notes, then optionally reorganize the material by exam question type for final-exam review.

## Safety First

- Treat CVS as an authenticated school platform. Only work with courses the user can access.
- Do not bypass login, payment, permission checks, or platform access controls.
- Do not upload or commit browser profiles, cookies, JWTs, raw API responses, videos, generated notes, or logs unless the user explicitly requests and the target is private.
- Prefer exporting platform-provided AI learning data: summaries, segment skims, mind maps, and transcripts. Do not download replay media unless the user explicitly asks and has permission (the ASR fallback in this skill requires downloading the audio-bearing stream; ask first).
- If preparing code for GitHub, keep it private by default when it names a school domain or course platform.

## What Is Crawled

Read `references/principles.md` when the user asks for the mechanism, asks whether it is safe/allowed, or wants documentation.

In short, this workflow does not scrape screen pixels or crack video streams. It opens the CVS `play-center` page in a controlled Chrome session, then requests the JSON endpoints that the official page already uses:

- `subject_vod_list_new`: list replay records for a teaching class, including week number, lesson number, date, replay status, teacher, and course id.
- `course/ai/getAiFunctionShow` (POST `{courseId}`): per-lesson AI feature flags. **Check this first** — all flags 0 means the platform never generated AI data for that lesson, and the three endpoints below return `data: null`.
- `course/ai/textSummary/{courseId}`: platform AI summary, mind map, and sometimes key points.
- `course/ai/summary/search/{courseId}`: richer full overview and segmented classroom skims when available.
- `course/ai/translate/{courseId}`: transcript/translation segments with timestamps.
- `course_vod_urls_new?courseId=...`: media availability and direct stream URLs. Used by the ASR fallback (with user permission). Note the `courseVodViewList`: **viewNum=1 is usually a screen-recording with no audio track**; classroom audio lives on viewNum=5 (aac) or viewNum=3 (pcm_alaw).

## User Inputs

Minimum input for any course:

- **CVS play-center URL**. This is the best single input because it opens the correct authenticated page origin. Both formats work:
  - Legacy/plain: contains `teclId=...` — used directly.
  - Encrypted share link: `#/play-center?mko2GS...` — the exporter captures the real teclId from the page's own network requests after login (visible browser window; first use needs manual login).
  Any replay URL from the target teaching class is enough; `teclId` is what lists the whole course/teaching-class replay set.

Minimum input after a course has already been exported:

- **Exam question types only**, if a recent `weekly_data.json` is already available in the workspace. Reuse that file with `--from-data` and skip browser crawling.

Useful optional inputs:

- **Weeks/scope**: `all`, `1-16`, or `9,11,12,13`. Default to `all` for arbitrary courses.
- **Exam question types**: natural language such as `名词解释, 简答题, 论述题, 列举题, 案例分析, 比较题`.
- **Course name / exam scope / teacher hints**: use only for file naming and prioritization; do not invent unavailable weeks or content.

If the user only provides `courseId`, ask for a full play-center URL or `teclId`. `courseId` alone identifies one lesson, but `teclId` is what lists the whole course/teaching-class replay set.

## Workflow

0. **Environment check first (new users).**
   - Run `python scripts/env_check.py` (add `--fix` to auto pip-install missing packages).
   - It verifies Python, ffmpeg, Chrome/Edge, websocket-client, faster-whisper (or a
     DASHSCOPE_API_KEY for cloud ASR), network/CVS reachability, and disk space; prints
     copy-paste install commands for anything missing. Guide the user through them.

1. Inspect local files before crawling.
   - Reuse an existing clean exporter if present (this skill's `scripts/` is the reference).
   - Check `.gitignore` before generating data.

2. **Run the unified pipeline (default path).**
   ```powershell
   python scripts/cvs_pipeline.py --url "<CVS play-center URL>" -o "<user-specified output dir>" --weeks all --prompt "<课程术语提示词>"
   ```
   One command covers the whole flow: resolve teclId (plain or encrypted share link) →
   auto-login (CAS) if needed → per lesson: grab platform AI subtitles when enabled, else
   download the audio-bearing stream, extract audio, silence-check, transcribe locally
   (`--engine local`, default) or via Bailian cloud (`--engine bailian`) → write
   `package_summary.json`. First use shows a browser window for manual login unless the
   session persists; pass `--visible` to force it.

3. Write the notes (agent work).
   - Read `package_summary.json`; for each lesson marked `ai-subtitles`, read
     `ai_data/*.json` (mind maps, summaries, `afterAssemblyList` transcript); for
     `transcribed`, read `回放媒体/*.transcript.txt`.
   - Organize by week → date → lesson; write knowledge-point notes with timestamps,
     correcting ASR mishears from context (e.g. "拍摄语言" → Python).
   - Produce the user's requested three-part structure: ① 全面笔记 (as complete as
     possible), ② 考点归纳 (exam points by importance, must-do problems highlighted),
     ③ 课程通知 (admin/announcements weakly related to content).

4. Optionally generate exam-type review.
   - Use the exporter's `--from-data` + `--exam-types` on saved AI data, or classify from
     transcripts yourself. Present predictions with basis, not guaranteed answers.

5. Validate before delivery.
   - Count lessons against `subject_vod_list_new`; state missing/silent/failed lessons
     explicitly in the notes.
   - Scan outputs for real tokens/cookies before sharing or committing.

### Legacy / advanced: exporter-only path

The exporter can still be run alone when you only want the platform AI data
(or the pipeline is unnecessary):

```powershell
python .\scripts\cvs_weekly_notes_exporter.py "<CVS play-center URL>" --weeks all --manual-login-timeout 120
python .\scripts\cvs_weekly_notes_exporter.py --from-data ".\outputs\weekly_xxx\weekly_data.json" --exam-types "名词解释,简答题,论述题"
```

## Commands

```powershell
# 0) 环境体检（首次使用；--fix 自动装缺的 pip 包）
python .\scripts\env_check.py --fix

# 1) 一条龙：解析链接 → AI字幕优先/无则下载转写 → 生成笔记数据包
python .\scripts\cvs_pipeline.py --url "<CVS play-center 链接>" -o "E:\课程笔记\高等数学" --weeks all --prompt "这是一节高等数学课，讲极限、导数、积分。"

# 云转写（本机不想装 faster-whisper 时；需要 DASHSCOPE_API_KEY）
python .\scripts\cvs_pipeline.py --url "<链接>" -o 输出目录 --engine bailian

# 只看有哪些课；分批处理
python .\scripts\cvs_pipeline.py --url "<链接>" --list
python .\scripts\cvs_pipeline.py --url "<链接>" --limit 3
```

Useful pipeline options: `--weeks all|1-16|9,11`, `--prompt`（课程术语，显著纠正误听）,
`--engine local|bailian`, `--model medium`, `--visible`（显示浏览器）, `--login-timeout 300`.

单独解析加密链接里的 teclId：`python .\scripts
esolve_tecl.py "<加密分享链接>"`。

## Field Notes (2026-10, from a full semester run)

- **AI gating**: `getAiFunctionShow` flags are per-lesson but in practice course-wide. All-zero means the school never enabled AI for this class — no summary/mindmap/transcript exists server-side; do not retry the endpoints, go straight to ASR.
- **Audio lives off the main stream**: viewNum=1 is the screen recording (no audio). Prefer viewNum=5 (aac); viewNum=3 (pcm_alaw) also works. Probe with `ffprobe -show_entries stream=codec_type` before downloading.
- **Media URLs**: `course_vod_urls_new` returns direct MP4 links on the campus VOD host, no auth header needed, supports HTTP Range (resume). Download with `curl -L -C -` in a retry loop rather than streaming ffmpeg straight from the URL — campus connections drop mid-transfer.
- **Silent tracks happen**: a lesson may record only a noise floor (mean around -72 dB). Detect before transcribing; gain cannot recover it — fall back to screen-recording frames/PPT or mark the lesson as unavailable in the notes.
- **Whisper on far-field classroom audio**: `medium` int8 on CPU is the practical floor for note quality; set `condition_on_previous_text=False` and a course-specific `initial_prompt`. Expect recurring mishears of technical terms and fix them while writing notes.
- **Ops**: strip trailing `\r` when piping URL lists on Windows; Git Bash has no `pgrep`; long jobs die with host sleep — run per lesson and keep `.transcript.json` as the resume marker.

## Output Expectations

With `cvs_pipeline.py -o <dir>`:

- `<dir>/package_summary.json`: per-lesson outcomes (`ai-subtitles` / `transcribed` / `silent` / `no-audio-view` / transient failures) — the agent's index for note writing.
- `<dir>/回放媒体/*.mp4|*.wav|*.transcript.txt|*.transcript.json`: media + timestamped transcripts.
- `<dir>/ai_data/*.json`: platform AI summaries/mind maps/subtitles when enabled.
- `<dir>/.pipeline_state.json`: idempotent state; reruns skip done lessons and retry transient failures.
- `weekly_data.json` / `weekly_notes.md` / `exam_type_review.md`: legacy exporter outputs (exporter-only path).
- Optional DOCX: use document tooling only after the Markdown content is correct.

## GitHub Hygiene

If the user wants to publish the tool:

- Publish only code, README, license, and safe examples.
- Add `.gitignore` for `.cvs-chrome-profile/`, `outputs/`, `raw/`, `weekly_data.json`, videos, docx notes, logs, `.env`, cookies, and token-like files.
- Run a sensitive scan before commit:

```powershell
rg -n "jwt-token|Authorization|Bearer|Cookie|password|token|SESSDATA|OPENAI_API_KEY|DASHSCOPE_API_KEY" -S .
```

It is acceptable for source code to contain literal header names such as `jwt-token`; it is not acceptable to contain real token values.
