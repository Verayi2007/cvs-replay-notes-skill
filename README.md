<div align="center">

> 🤖 **给 AI Agent**：用户让你使用本仓库时，请先完整阅读 **[AGENT_GUIDE.md](AGENT_GUIDE.md)**，
> 然后扮演"导师"角色，按其阶段（环境体检 → 首次登录 → 爬取转写 → 生成笔记）逐步引导用户。

</div>

<div align="center">

# CVS 回放笔记.skill

> “把课程回放蒸馏成三段式学习笔记：全面课堂笔记 / 考点归纳 / 课程通知。”

</div>

---

一个给 Agent 用的课程回放整理 skill：把你有权限访问的 CVS（东南大学课程平台）回放
整理成**三段式学习笔记**。平台有 AI 字幕就直接抓字幕，没有就走本地/云端转写，
全程幂等可续跑。仓库地址：<https://github.com/Verayi2007/cvs-replay-notes-skill>

> 🔀 想要"按考试题型整理押题材料"？用姊妹仓库：<https://github.com/Verayi2007/cvs-exam-cram-skill>

# 快速开始（三条命令）

```powershell
# 0) 环境体检：缺什么会给出安装命令（--fix 自动装 pip 包）
python scripts/env_check.py --fix

# 1) 一条龙：解析链接 → 有 AI 字幕直接爬字幕，没有就下载转写 → 生成笔记数据包
python scripts/cvs_pipeline.py --url "<回放链接>" -o "你的保存目录" --weeks all

# 2) 把输出目录交给你的 Agent，按 AGENT_GUIDE.md 生成三段式课程笔记
```

环境不全？两种低门槛路线任选：
- 本地转写：`pip install faster-whisper` + ffmpeg（免费，一次性约 500MB）
- 云转写：开通阿里云百炼拿一个 `DASHSCOPE_API_KEY`（不装本地推理环境）

# 发给 Agent 的话（复制即用）

```text
请使用这个 GitHub 仓库的 skill，帮我爬取这个课程回放并生成三段式课程笔记：
https://github.com/Verayi2007/cvs-replay-notes-skill
回放链接：【粘贴 play-center 链接】
保存到：【你的目录】
```

链接新旧格式都可以（明文 teclId 或 `?mko2GS...` 加密分享链接，Agent 会自动解析）。

# 会生成什么

```text
<输出目录>/
├── 课程笔记.md            # 三段式：课程通知(置顶) / 全面课堂笔记 / 考点归纳
├── package_summary.json   # 每节课的处理结果索引
├── 回放媒体/               # 视频 + 音频 + 带时间戳转写稿
└── ai_data/               # 平台 AI 字幕/摘要（开通的课程）
```

三段式的含义：
1. **全面课堂笔记**——上课讲了什么尽量全列，保留时间戳，可回放定位
2. **考点归纳**——对第一部分智能压缩：必考/常考/了解分层，必做题着重标出，附自测题
3. **课程通知**——调课、作业、考试等事务信息，置顶方便查

# 常见情况

- **刚下课看不到回放**：平台还在转码（`vodStatus -3`），半小时后再跑一次即可
- **某节课标记 silent / no-audio-view**：那节课录音静音或只有无声录屏，无法转写，只能看画面
- **加密分享链接**：直接用，Agent 会自动从页面请求中解析真实 teclId
- **校外访问**：先启动 aTrust/校园网客户端再运行
- **作业请自己写**：本工具用于复习整理，不代替你完成作业（^_^）

# 安全与合规

- 只用于你本人有权限访问的课程
- 受控浏览器的登录凭据只存本地（`.cvs-chrome-profile/`），不要外传该目录
- 默认不下载视频（转写所需音轨除外），生成的笔记不上传
- 提交或公开修改前扫描敏感信息：
  `rg -n "jwt-token|Authorization|Bearer|Cookie|password|token|SESSDATA" -S .`

# 更新日志

### 2026-10

- 定位收敛：本仓库专注**三段式学习笔记**；按考试题型整理押题材料的功能迁至姊妹仓库
  [cvs-exam-cram-skill](https://github.com/Verayi2007/cvs-exam-cram-skill)
- 新增统一入口 `cvs_pipeline.py`（解析链接 → AI字幕优先/无则下载转写 → 笔记数据包）
- 新增 `env_check.py` 环境体检（缺什么给安装命令，`--fix` 自动装 pip 包）
- 新增 `login_once.py` 首次登录引导 + `AGENT_GUIDE.md` Agent 导师剧本
- 新增百炼云转写引擎（`--engine bailian`，本机零推理环境）
- 支持加密分享链接自动解析 teclId；AI 可用性门控；静音轨检测；断点续传

## 许可证

MIT
