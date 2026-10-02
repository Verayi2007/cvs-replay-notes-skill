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

1. Inspect local files before crawling.
   - Reuse an existing clean exporter script if present, such as `cvs-weekly-notes-exporter/src/cvs_weekly_notes_exporter.py` or this skill's `scripts/cvs_weekly_notes_exporter.py`.
   - Check `.gitignore` before generating data.

2. Run the exporter with a visible browser on first use.
   - Use the user's real CVS play-center URL (plain teclId or encrypted share link).
   - Ask the user to log in manually in the opened browser if needed.
   - Keep the browser profile local and ignored, for example `.cvs-chrome-profile/`.
   - If the URL is encrypted and you only need the id (not a full crawl), run `scripts/resolve_tecl.py` first and continue with the plain URL.

3. Select replay records by week.
   - Use `weekNo`/`weekNumber` from `subject_vod_list_new`.
   - Include only records with `vodStatus == 5` unless the user asks to inspect unavailable records. `vodStatus -3` means the replay is still transcoding (common right after class); re-crawl later. `weekNo` may be null for make-up/orientation records — keep them, do not invent a week number.
   - Preserve two lessons per week when present. Do not invent a missing week.

4. Check AI availability, then fetch AI learning data per selected `courseId`.
   - The exporter queries `getAiFunctionShow` per lesson first. When all flags are 0 it skips the AI endpoints and marks the lesson `__ai_disabled__` instead of writing empty shells — do not treat `data: null` responses as a bug in that case.
   - Save raw JSON only inside an ignored local output directory.
   - Prefer `summary/search` over `textSummary.summary` when it has `fullOverview` or `documentSkims`.
   - Use `translate.afterAssemblyList` for timestamped examples and transcript evidence.

5. ASR fallback when platform AI data is disabled (ask the user before downloading media).
   - Download the audio-bearing stream (viewNum=5 or 3, NOT viewNum=1) with `curl -L -C -` (the VOD server supports resume; long single connections drop on campus networks).
   - Run `scripts/transcribe_lessons.py` on the files: it extracts 16 kHz mono audio, skips effectively-silent tracks (`volumedetect` mean below -55 dB — a noise-floor track cannot be recovered by gain), then transcribes with faster-whisper.
   - Use the `medium` model by default on CPU (~1.3-1.5× realtime; `small` systematically mishears domain terms). Pass an `--initial prompt` naming the course and its terminology to fix recurring mishears (e.g. Python heard as "拍摄语言", 函数 as "韩词").
   - Transcripts are saved as `.transcript.txt` (`[mm:ss] line`) and `.transcript.json`. Then write knowledge-point notes from the transcript yourself (step 6), correcting obvious mishears from context and keeping timestamps.

6. Generate notes.
   - Organize by week, then by lesson/date.
   - Write knowledge-point notes, not a third-person diary of what the teacher did.
   - Include timestamps for segmented knowledge points when available.
   - For open-book exam notes, add answer-ready sections only after detailed weekly notes exist.

7. Optionally generate exam-type review.
   - Use `--exam-types` when the user gives question types.
   - Classify candidates from key points, segment skims, mind maps, and transcript samples.
   - Present results as predictions with basis, not guaranteed exam answers.
   - Read `references/exam_planning.md` when designing richer exam-ready documents.

8. Optionally append a self-test section.
   - For skill-type exams (e.g. programming courses where "read this program and give the output" carries most of the points), append a small quiz set derived strictly from what the teacher actually covered: concept T/F, recall-the-number, program-output, and find-the-bug items, with a separate answer key explaining each.
   - Quiz content must stay inside material already taught in the transcripts — no forward references to untaught constructs.

9. Validate before delivery.
   - Count selected weeks and lessons against `subject_vod_list_new`.
   - Confirm missing weeks explicitly, e.g. "第10周无可用回放".
   - Confirm any lesson skipped as silent or AI-disabled is stated in the notes.
   - Scan outputs for real tokens/cookies before sharing or committing.

## Commands

Use the bundled script when no project-specific exporter is available:

```powershell
python .\scripts\cvs_weekly_notes_exporter.py "<CVS play-center URL>" --weeks all --manual-login-timeout 120
```

Resolve the teclId behind an encrypted share link only:

```powershell
python .\scripts\resolve_tecl.py "<CVS share link with mko2GS... blob>"
```

Local ASR fallback (platform AI disabled; ask before downloading media):

```bash
# China networks: mirror + disable Xet are set as script defaults; override by exporting your own.
export HF_ENDPOINT=https://hf-mirror.com HF_HUB_DISABLE_XET=1
python ./scripts/transcribe_lessons.py lesson1.mp4 lesson2.mp4 \
  --model medium --prompt "这是一节大学C++编程课录音，讲函数、变量、循环、编译型语言。"
```

Reclassify existing data by exam question type without crawling again:

```powershell
python .\scripts\cvs_weekly_notes_exporter.py --from-data ".\outputs\weekly_xxx\weekly_data.json" --exam-types "名词解释,简答题,论述题,列举题,案例分析"
```

Useful options:

```text
--weeks 9-15
--from-data ".\outputs\weekly_xxx\weekly_data.json"
--exam-types "名词解释,简答题,论述题,列举题,案例分析"
--output outputs
--manual-login-timeout 120
--headless
--user-data-dir ./.cvs-chrome-profile
--chrome-path "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

## Field Notes (2026-10, from a full semester run)

- **AI gating**: `getAiFunctionShow` flags are per-lesson but in practice course-wide. All-zero means the school never enabled AI for this class — no summary/mindmap/transcript exists server-side; do not retry the endpoints, go straight to ASR.
- **Audio lives off the main stream**: viewNum=1 is the screen recording (no audio). Prefer viewNum=5 (aac); viewNum=3 (pcm_alaw) also works. Probe with `ffprobe -show_entries stream=codec_type` before downloading.
- **Media URLs**: `course_vod_urls_new` returns direct MP4 links on the campus VOD host, no auth header needed, supports HTTP Range (resume). Download with `curl -L -C -` in a retry loop rather than streaming ffmpeg straight from the URL — campus connections drop mid-transfer.
- **Silent tracks happen**: a lesson may record only a noise floor (mean around -72 dB). Detect before transcribing; gain cannot recover it — fall back to screen-recording frames/PPT or mark the lesson as unavailable in the notes.
- **Whisper on far-field classroom audio**: `medium` int8 on CPU is the practical floor for note quality; set `condition_on_previous_text=False` and a course-specific `initial_prompt`. Expect recurring mishears of technical terms and fix them while writing notes.
- **Ops**: strip trailing `\r` when piping URL lists on Windows; Git Bash has no `pgrep`; long jobs die with host sleep — run per lesson and keep `.transcript.json` as the resume marker.

## Output Expectations

- `weekly_data.json`: structured local data for follow-up processing (includes per-lesson `aiFunctionShow`).
- `raw/*.json`: raw local API responses; keep ignored/private.
- `weekly_notes.md`: week-organized notes; carries a prominent banner when platform AI data is unavailable course-wide.
- `*.transcript.txt` / `*.transcript.json`: local ASR output (ASR fallback path).
- `exam_type_review.md`: generated only when `--exam-types` is provided.
- Optional DOCX: use the document tooling only after the Markdown content is correct.

## GitHub Hygiene

If the user wants to publish the tool:

- Publish only code, README, license, and safe examples.
- Add `.gitignore` for `.cvs-chrome-profile/`, `outputs/`, `raw/`, `weekly_data.json`, videos, docx notes, logs, `.env`, cookies, and token-like files.
- Run a sensitive scan before commit:

```powershell
rg -n "jwt-token|Authorization|Bearer|Cookie|password|token|SESSDATA|OPENAI_API_KEY|DASHSCOPE_API_KEY" -S .
```

It is acceptable for source code to contain literal header names such as `jwt-token`; it is not acceptable to contain real token values.
