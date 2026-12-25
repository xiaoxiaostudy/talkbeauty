---
name: talkbeauty
description: Lightweight talking-head video beauty & filter CLI with a local web tuning UI and saved user profiles. Use it before auto-editing raw talking-head footage to apply the user's remembered beauty look (talkbeauty apply), or to let the user tune and save their own look (talkbeauty tune).
---

# talkbeauty — AI 自动剪辑口播美颜 Skill

在拿到用户的口播原片、进入自动剪辑（去气口、加字幕、加动画）之前，先完成自然美颜与调色。
**核心原则：优先使用用户自己保存的专属美颜配置**，没有保存过时再引导用户调参或使用 AI 自动调参。

## 安装（首次）
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install .
# 需要 ffmpeg：macOS brew install ffmpeg / Ubuntu sudo apt install ffmpeg
```
人脸模型已随包内置（`src/talkbeauty/models/face_landmarker.task`），无需联网下载。

## 决策流程

### A. 用户已经保存过专属配置 → 一键套用
```bash
talkbeauty profile list                 # 查看是否有配置、哪个是默认
talkbeauty apply <input.mp4> <output.mp4>            # 用默认配置
talkbeauty apply <input.mp4> <output.mp4> --profile <name>
```
- 成功时输出 JSON，其中 `"applied": {"profile": "default", ...}` 表示使用了哪个配置，`params` 为实际参数。
- 输出为 H.264 + 原音频无损复制，可直接交给下游剪辑。

### B. 还没有保存配置 → 让用户在网页上调出自己的效果
`talkbeauty apply` 在没有配置时会退出码 2 并提示先运行 `talkbeauty tune`。此时：
```bash
talkbeauty tune <input.mp4>               # 启动本机调参页 http://127.0.0.1:8765/
talkbeauty tune <input.mp4> --no-browser  # 服务器/无界面环境
```
- 告诉用户打开的地址。用户在页面上：切换代表帧 → 拖动分割线对比原片/美颜后 → 选预设或点「✨ AI 自动推荐参数」→ 拖动 7 个滑块 → 点击「💾 保存为我的专属美颜配置」。
- 用户说保存好之后，运行 `talkbeauty profile show default` 确认，然后执行 A 的 `talkbeauty apply`。
- 如果用户不想手动调，可改用 C 的 AI 自动调参，或 `talkbeauty apply in.mp4 out.mp4 --fallback auto`。

### C. AI 自动分析调参（用户没有偏好时）
```bash
talkbeauty analyze <input.mp4> --out-json report.json --preview preview.jpg
```
- 输出 `report.json`（`recommended_preset`、`params`、中文 `diagnosis`）和 `preview.jpg`（Before/After + 面部 1:1 放大对比）。
- 用图片读取工具检查 `preview.jpg`：五官是否锐利、磨皮是否自然、油光是否去除、脸型是否自然。
- 渲染：
  ```bash
  talkbeauty process <input.mp4> <clean.mp4> --auto [--deshine 0.6]
  talkbeauty process <input.mp4> <clean.mp4> --params report.json
  talkbeauty process <input.mp4> <clean.mp4> --profile default --deshine 0.6   # 在用户配置基础上临时微调
  ```
- 如果用户满意这次自动结果，可帮他存成配置：`talkbeauty profile save default --from-json report.json`。

## 配置管理命令
| 命令 | 作用 |
| --- | --- |
| `talkbeauty profile list` | 列出 `~/.talkbeauty/profiles/` 下的配置并标出默认 |
| `talkbeauty profile show [name]` | 打印配置 JSON 参数 |
| `talkbeauty profile save <name> [--smooth .. --blemish ..] [--preset ..] [--from-json ..] [--set-default]` | 保存/更新配置 |
| `talkbeauty profile set-default <name>` | 设置默认配置（写入 `~/.talkbeauty/config.json`） |
| `talkbeauty profile delete <name>` | 删除配置 |
| `talkbeauty profile path` | 显示配置存储位置 |

## 微调建议
1. 五官与眼镜：戴粗框眼镜且镜框边缘轻微模糊时加 `--exclude-glasses`。
2. 肤质：磨皮偏强时 `smooth` 降低 0.08–0.12；仍有痘印时 `blemish` 提高 0.10。
3. 油光与亮度：额头/鼻梁仍反光时 `deshine` 调到 0.55–0.70；偏暗/偏黄时调 `exposure` / `warmth`。
4. 脸型与大眼：`slim` 建议 0.08–0.22，`eye` 建议 0.06–0.18。

## 常用参数速查
| 参数 | 范围 | 说明 |
| --- | --- | --- |
| `--preset` | `natural` / `warm` / `cool` / `bright` | 4 套口播场景滤镜预设 |
| `--smooth` | `0.0 .. 1.0` | 高低频分离磨皮 |
| `--blemish` | `0.0 .. 1.0` | 痘印/泛红瑕疵抑制 |
| `--deshine` | `0.0 .. 1.0` | 去油光 |
| `--whiten` | `0.0 .. 1.0` | 皮肤提亮 |
| `--tone` | `0.0 .. 1.0` | 肤色均匀 |
| `--slim` | `0.0 .. 1.0` | 轻度瘦脸 |
| `--eye` | `0.0 .. 1.0` | 轻度大眼 |
| `--exposure` / `--warmth` / `--contrast` / `--saturation` | `-1.0 .. 1.0` | 全局调色（`warmth` 即页面上的「色温 Tone」） |
| `--exclude-glasses` | flag | 眼镜框保护 |
