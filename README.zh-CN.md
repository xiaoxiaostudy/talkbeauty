# talkbeauty — 口播视频轻量美颜套件（网页调参 + 记住专属配置 + AI 一键套用）

<p align="right"><a href="README.md">English</a> | <b>简体中文</b></p>

> **talkbeauty** is a lightweight, CPU-only talking-head beauty & filter toolkit for AI-agent video editing pipelines. Tune your look once on a local web page with a draggable Before/After split slider, save it as your personal profile (`~/.talkbeauty/`), and from then on your AI applies it to every raw clip with one command: `talkbeauty apply input.mp4 output.mp4`. Works on macOS / Linux / Windows (WSL), no GPU required. MIT licensed.

![talkbeauty 调参页面](docs/tune_ui_preview.png)

---

## 🤖 一键让你的 AI 安装（复制下面这段发给你的 AI）

把下面这段话直接发给 **Claude Code / Cursor / Codex / Grok Bot** 等任意 AI 助手：

```text
请帮我安装并配置 talkbeauty 口播美颜工具：
1. git clone https://github.com/xiaoxiaostudy/talkbeauty.git 并进入目录
2. 创建虚拟环境并安装：python3 -m venv .venv && source .venv/bin/activate && pip install .
   （如果系统没有 ffmpeg，请先帮我安装 ffmpeg）
3. 用我的一段口播原片启动调参页面：talkbeauty tune <我的口播原片.mp4>
4. 告诉我在浏览器里打开的地址，我自己拖动滑块调出喜欢的美颜效果，并点击「保存为我的专属美颜配置」
5. 我保存好之后，请运行 talkbeauty profile show default 确认配置已保存；
   以后我发给你任何口播原片，都先运行 talkbeauty apply <原片.mp4> <美颜后.mp4> 一键套用我的专属美颜参数，再进入后续剪辑。
```

> 如果你已经把视频路径告诉 AI，它会自动替换 `<我的口播原片.mp4>`。

---

## ✨ 三步工作流

| 步骤 | 谁来做 | 做什么 |
| --- | --- | --- |
| **1. AI 安装** | 你的 AI | `git clone` + `pip install .`，模型已内置，离线可用 |
| **2. 网页调参并保存** | 你 | `talkbeauty tune 原片.mp4` 打开调参页，拖滑块实时对比「原片 / 美颜后」，点 **「保存为我的专属美颜配置」** |
| **3. 以后一键套用** | 你的 AI | 你只要把原片发给 AI 说一句「美颜一下」，AI 运行 `talkbeauty apply 原片.mp4 美颜后.mp4` 即可套用你保存的参数 |

---

## 📦 安装

需要 **Python ≥ 3.10** 和 **ffmpeg**（macOS：`brew install ffmpeg`；Ubuntu/Debian：`sudo apt install ffmpeg`）。

```bash
git clone https://github.com/xiaoxiaostudy/talkbeauty.git
cd talkbeauty
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .
talkbeauty --help
```

也可以直接从 Git 安装：

```bash
pip install "git+https://github.com/xiaoxiaostudy/talkbeauty.git"
```

MediaPipe 人脸关键点模型 `face_landmarker.task`（约 3.7 MB）已打包在 `src/talkbeauty/models/` 内，安装后**无需联网下载**，国内网络也不会卡在 Google 存储下载上。

---

## 🎛 网页调参页面 `talkbeauty tune`

```bash
talkbeauty tune my_video.mp4              # 打开 http://127.0.0.1:8765/
talkbeauty tune my_video.mp4 --port 9000  # 指定端口
talkbeauty tune photo.jpg --no-browser   # 也可以用一张截图；不自动打开浏览器
talkbeauty tune my_video.mp4 --lang en    # 界面语言：auto（默认，跟随浏览器）/ en / zh，页面右上角也可随时切换 EN / 中文
talkbeauty tune                          # 不带文件启动，之后在页面里拖入视频/图片
```

页面功能：

- **代表帧切换**：自动从视频的开头 / 前段 / 中间 / 后段 / 结尾抽取 5 张代表帧（优先保留检测到人脸的帧），方便检查整段视频不同光线下的效果；也可以直接把本地图片或短视频拖进页面。
- **原片 / 美颜后 分割对比**：拖动竖向分割线，实时对比左边「原片 Before」和右边「美颜后 After」；也可切换「原片 / 对比 / 美颜后」三种视图。拖动任意滑块后约 0.1 秒即刷新预览。
- **快速预设**：自然清透 `natural`、暖调知识博主 `warm`、冷白极简 `cool`、暗光提气色 `bright`。
- **✨ AI 自动推荐参数**：分析画面亮度、色温、油光和瑕疵，自动填入推荐起点参数，并用中文或英文解释原因（跟随界面语言）。
- **7 个核心滑块（带实时数值）**：

| 滑块 | 参数 | 范围 |
| --- | --- | --- |
| 磨皮 Smooth | `smooth` | 0.0 – 1.0 |
| 去痘/瑕疵 Blemish | `blemish` | 0.0 – 1.0 |
| 去油光 Deshine | `deshine` | 0.0 – 1.0 |
| 提亮/美白 Whiten | `whiten` | 0.0 – 1.0 |
| 色温 Tone | `warmth`（负=冷白，正=暖调） | -1.0 – 1.0 |
| 轻度瘦脸 Slim | `slim` | 0.0 – 0.5 |
| 轻度大眼 Eye | `eye` | 0.0 – 0.5 |

  「进阶调色」里还有曝光 `exposure`、匀肤 `tone`、对比度 `contrast`、饱和度 `saturation` 和「戴眼镜保护镜框」。
- **💾 保存为我的专属美颜配置**：输入配置名（默认 `default`），点击保存，立即写入 `~/.talkbeauty/profiles/<名称>.json`，页面显示以后一键套用的命令 `talkbeauty apply input.mp4 output.mp4`。

调参服务只监听本机 `127.0.0.1`，不会暴露到局域网。按 `Ctrl+C` 关闭。

---

## 💾 专属配置与一键套用

配置保存在 `~/.talkbeauty/`：

```text
~/.talkbeauty/config.json            # 记录当前默认配置名
~/.talkbeauty/profiles/default.json  # 你的专属美颜参数
~/.talkbeauty/profiles/<name>.json   # 其他命名配置（如 直播、户外）
```

（可用环境变量 `TALKBEAUTY_HOME` 改到其他目录。）

```bash
# 一键套用默认配置（AI 最常用的一条命令）
talkbeauty apply raw.mp4 beauty.mp4

# 套用指定配置，或临时微调某个参数
talkbeauty apply raw.mp4 beauty.mp4 --profile 直播
talkbeauty apply raw.mp4 beauty.mp4 --deshine 0.65

# 管理配置
talkbeauty profile list                       # 列出所有配置并标出默认
talkbeauty profile show [name]                # 查看某个配置的 JSON 参数
talkbeauty profile save default --smooth 0.4 --deshine 0.55 --slim 0.15
talkbeauty profile save warm2 --preset warm   # 从预设创建
talkbeauty profile save mine --from-json report.json   # 从 analyze 报告创建
talkbeauty profile set-default 直播            # 切换默认配置
talkbeauty profile delete warm2
```

如果还没有保存任何配置，`talkbeauty apply` 会停止并提示先运行 `talkbeauty tune`；也可以加 `--fallback auto`（改用 AI 自动调参）或 `--fallback natural`（改用 natural 预设）。

`process` 同样支持 `--profile`：

```bash
talkbeauty process raw.mp4 beauty.mp4 --profile default
```

---

## 🧠 核心能力（全部保留）

- **智能人脸与皮肤遮罩**：基于 MediaPipe 478 关键点构建羽化皮肤遮罩，严格避开眼睛、眉毛、嘴唇、鼻孔（可选 `--exclude-glasses` 避开眼镜框）。
- **高低频分离磨皮 + 去痘去瑕**（`--smooth`, `--blemish`）：抹平中频痘印和肤色不均，保留真实皮肤微纹理。
- **去油光**（`--deshine`）：识别额头、鼻梁、两颊的高亮低饱和反光区，拉回周围自然肤色。
- **匀肤提气色**（`--whiten`, `--tone`）。
- **轻度瘦脸 & 大眼（带自适应时间防抖）**（`--slim`, `--eye`）。
- **4 套口播滤镜预设**（`--preset natural|warm|cool|bright`）。
- **AI 自动分析调参**（`analyze` & `process --auto`）。
- **原声音频无损复制**：输出 H.264 (`yuv420p`, `+faststart`) + 原 AAC 音频直接 copy。

### AI 自动分析
```bash
talkbeauty analyze raw.mp4 --out-json report.json --preview preview.jpg
talkbeauty analyze raw.mp4 --lang en     # 诊断理由输出英文（默认中文）
talkbeauty process raw.mp4 clean.mp4 --auto
talkbeauty process raw.mp4 clean.mp4 --params report.json
talkbeauty process raw.mp4 clean.mp4 --preset natural --smooth 0.4 --deshine 0.5 --slim 0.15 --eye 0.1
talkbeauty presets
```

## 常用参数速查
| 参数 | 范围 | 说明 |
| --- | --- | --- |
| `--preset` | `natural` / `warm` / `cool` / `bright` | 4 套口播场景滤镜预设 |
| `--smooth` | `0.0 .. 1.0` | 高低频分离磨皮（保留皮肤纹理） |
| `--blemish` | `0.0 .. 1.0` | 局部痘印/泛红瑕疵抑制 |
| `--deshine` | `0.0 .. 1.0` | T 区/额头/鼻梁去油光 |
| `--whiten` | `0.0 .. 1.0` | 皮肤柔和提亮去黄 |
| `--tone` | `0.0 .. 1.0` | 肤色均匀度调整 |
| `--slim` | `0.0 .. 1.0` | 轻度瘦脸（带帧间防抖） |
| `--eye` | `0.0 .. 1.0` | 轻度大眼（带帧间防抖） |
| `--exposure` | `-1.0 .. 1.0` | 全局曝光微调 |
| `--warmth` | `-1.0 .. 1.0` | 全局色温（负=清冷去黄，正=暖调） |
| `--contrast` | `-1.0 .. 1.0` | 全局对比度 |
| `--saturation` | `-1.0 .. 1.0` | 全局自然饱和度 |
| `--exclude-glasses` | flag | 戴眼镜时增加镜框与鼻梁保护区 |

## 给 AI Agent 的说明
见 [SKILL.md](SKILL.md)。

## License
[MIT](LICENSE) © 2026 Xiaoxiao Wang
