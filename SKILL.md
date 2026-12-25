---
name: talkbeauty
description: Lightweight talking-head video beauty & filter CLI with a bilingual (English / 中文) local web tuning UI and saved user profiles. Use it before auto-editing raw talking-head footage to apply the user's remembered beauty look (talkbeauty apply), or to let the user tune and save their own look (talkbeauty tune). 口播视频轻量美颜工具：优先套用用户保存的专属美颜配置。
---

# talkbeauty — AI Agent Skill (English / 中文)

Talk to the user in their own language. The tuning page is bilingual: it follows the browser language, and `--lang en|zh` forces a starting language.

用用户的语言与其交流。调参页面支持中英双语：默认跟随浏览器语言，也可用 `--lang en|zh` 指定初始语言。

## Install / 安装 (first time / 首次)
```bash
git clone https://github.com/xiaoxiaostudy/talkbeauty.git && cd talkbeauty
python3 -m venv .venv && source .venv/bin/activate
pip install .
# ffmpeg required / 需要 ffmpeg: macOS: brew install ffmpeg · Ubuntu: sudo apt install ffmpeg
```
The face model is bundled (`src/talkbeauty/models/face_landmarker.task`); no download needed. 人脸模型已内置，无需联网下载。

## Decision flow / 决策流程

**Rule / 原则:** prefer the user's own saved profile. Only if none exists, guide the user to tune one, or use AI auto-tuning.
**优先使用用户自己保存的专属美颜配置**；没有保存过时，再引导用户调参或使用 AI 自动调参。

### A. A profile is saved → apply it in one step / 已保存配置 → 一键套用
```bash
talkbeauty profile list                              # saved profiles + which is default / 查看配置与默认项
talkbeauty apply <input.mp4> <output.mp4>             # default profile / 默认配置
talkbeauty apply <input.mp4> <output.mp4> --profile <name>
```
- On success the JSON contains `"applied": {"profile": "default", ...}` and the `params` actually used.
- 成功时 JSON 中 `"applied"` 表示使用的配置，`params` 为实际参数。
- Output is H.264 with the original audio copied untouched; hand it to the downstream editor.
- 输出 H.264 + 原音频无损复制，可直接交给下游剪辑。

### B. No profile yet → let the user tune in the browser / 尚无配置 → 让用户在网页调参
`talkbeauty apply` exits with code 2 and a hint to run `talkbeauty tune` when no profile exists.
没有配置时 `talkbeauty apply` 退出码为 2，并提示先运行 `talkbeauty tune`。
```bash
talkbeauty tune <input.mp4>                 # http://127.0.0.1:8765/ (language auto / 语言自动)
talkbeauty tune <input.mp4> --lang en       # English UI / 英文界面
talkbeauty tune <input.mp4> --lang zh       # Chinese UI / 中文界面
talkbeauty tune <input.mp4> --no-browser    # headless / server environments / 无界面环境
```
- Give the user the URL. On the page they switch frames → drag the divider to compare Before/After → pick a preset or click **AI Auto-Tune / ✨ AI 自动推荐参数** → adjust the 7 sliders → click **Save as My Beauty Profile / 💾 保存为我的专属美颜配置**.
- 告诉用户打开地址。用户在页面上：切换代表帧 → 拖动分割线对比 → 选预设或点 AI 自动推荐 → 调 7 个滑块 → 保存专属配置。
- After the user says it is saved, run `talkbeauty profile show default` to confirm, then do step A.
- 用户说保存好后，运行 `talkbeauty profile show default` 确认，再执行 A。
- If the user doesn't want to tune manually, use C, or `talkbeauty apply in.mp4 out.mp4 --fallback auto`.
- 用户不想手动调时，可用 C，或 `talkbeauty apply in.mp4 out.mp4 --fallback auto`。

### C. AI auto-tuning (no user preference) / AI 自动分析调参（用户没有偏好时）
```bash
talkbeauty analyze <input.mp4> --out-json report.json --preview preview.jpg             # Chinese diagnosis / 中文诊断
talkbeauty analyze <input.mp4> --lang en --out-json report.json --preview preview.jpg   # English diagnosis / 英文诊断
```
- `report.json` contains `recommended_preset`, `params`, `diagnosis` and `lang`; `preview.jpg` shows Before/After plus a 1:1 face detail comparison.
- `report.json` 含 `recommended_preset`、`params`、`diagnosis`、`lang`；`preview.jpg` 为前后对比 + 面部 1:1 细节对比。
- Inspect `preview.jpg`: facial features sharp, smoothing natural, shine removed, face shape natural.
- 检查 `preview.jpg`：五官锐利、磨皮自然、油光去除、脸型自然。
- Render / 渲染:
  ```bash
  talkbeauty process <input.mp4> <clean.mp4> --auto [--deshine 0.6]
  talkbeauty process <input.mp4> <clean.mp4> --params report.json
  talkbeauty process <input.mp4> <clean.mp4> --profile default --deshine 0.6   # tweak on top of the saved profile / 在用户配置上临时微调
  ```
- If the user likes the auto result, save it: `talkbeauty profile save default --from-json report.json`.
- 如果用户满意自动结果，可保存为配置：`talkbeauty profile save default --from-json report.json`。

## Profile commands / 配置管理命令
| Command | English | 中文 |
| --- | --- | --- |
| `talkbeauty profile list` | List profiles in `~/.talkbeauty/profiles/` and mark the default | 列出配置并标出默认 |
| `talkbeauty profile show [name]` | Print a profile's JSON parameters | 打印配置 JSON 参数 |
| `talkbeauty profile save <name> [--smooth .. --blemish ..] [--preset ..] [--from-json ..] [--set-default]` | Save or update a profile | 保存/更新配置 |
| `talkbeauty profile set-default <name>` | Set the default profile (`~/.talkbeauty/config.json`) | 设置默认配置 |
| `talkbeauty profile delete <name>` | Delete a profile | 删除配置 |
| `talkbeauty profile path` | Show where profiles are stored | 显示配置存储位置 |

## Tuning tips / 微调建议
1. Glasses: add `--exclude-glasses` if thick frames get slightly blurred. 戴粗框眼镜且镜框边缘轻微模糊时加 `--exclude-glasses`。
2. Texture: if smoothing looks too flat, lower `smooth` by 0.08–0.12; if blemishes remain, raise `blemish` by 0.10. 磨皮偏强时降低 `smooth`；仍有痘印时提高 `blemish`。
3. Shine and light: if the forehead/nose still shines, set `deshine` to 0.55–0.70; for dark or yellow footage adjust `exposure` / `warmth`. 仍有反光时 `deshine` 调到 0.55–0.70；偏暗/偏黄时调 `exposure` / `warmth`。
4. Shape: keep `slim` around 0.08–0.22 and `eye` around 0.06–0.18. `slim` 建议 0.08–0.22，`eye` 建议 0.06–0.18。

## Parameter reference / 常用参数速查
| Parameter | Range | English | 中文 |
| --- | --- | --- | --- |
| `--preset` | `natural` / `warm` / `cool` / `bright` | Look presets | 口播滤镜预设 |
| `--smooth` | `0.0 .. 1.0` | Skin smoothing | 高低频分离磨皮 |
| `--blemish` | `0.0 .. 1.0` | Blemish removal | 痘印/泛红抑制 |
| `--deshine` | `0.0 .. 1.0` | De-shine | 去油光 |
| `--whiten` | `0.0 .. 1.0` | Skin brightening | 皮肤提亮 |
| `--tone` | `0.0 .. 1.0` | Skin tone evening | 肤色均匀 |
| `--slim` | `0.0 .. 1.0` | Subtle slimming | 轻度瘦脸 |
| `--eye` | `0.0 .. 1.0` | Subtle eye enlargement | 轻度大眼 |
| `--exposure` / `--warmth` / `--contrast` / `--saturation` | `-1.0 .. 1.0` | Global grading (`warmth` = the UI "Tone" slider) | 全局调色（`warmth` 即页面「色温 Tone」） |
| `--exclude-glasses` | flag | Protect glasses frames | 眼镜框保护 |
| `--lang` | `analyze`: `zh`/`en`; `tune`: `auto`/`en`/`zh` | Diagnosis / UI language | 诊断/界面语言 |
