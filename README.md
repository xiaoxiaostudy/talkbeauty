# talkbeauty — Talking-head Beauty CLI + Visual Tuning UI for AI Agents

<p align="right"><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

**Tune your look once. Let your AI apply it forever.**

`talkbeauty` is a lightweight, CPU-only beauty and color toolkit for talking-head videos, built for AI-agent editing pipelines. Open a local web page, drag a few sliders while comparing **Before / After** in real time, and save the result as your personal profile. From then on, whenever you hand a raw clip to your AI, it applies *your* look with a single command:

```bash
talkbeauty apply input.mp4 output.mp4
```

Works on macOS, Linux and Windows (WSL). No GPU required. MIT licensed. The tuning page is **bilingual (English / 中文)** and switches automatically with your browser language.

![talkbeauty tuning UI (English)](docs/tune_ui_preview_en.png)

---

## 🤖 Copy this prompt to your AI

Paste this into **Claude Code, Cursor, Codex, Grok Bot** or any other AI coding assistant:

```text
Please install and set up talkbeauty, a talking-head video beauty tool:
1. git clone https://github.com/xiaoxiaostudy/talkbeauty.git and cd into the folder.
2. Create a virtual environment and install: python3 -m venv .venv && source .venv/bin/activate && pip install .
   (If ffmpeg is not installed, please install it for me.)
3. Start the tuning page with one of my talking-head clips: talkbeauty tune <my_talking_head_video.mp4> --lang en
4. Tell me the URL it opened. I will drag the sliders to find the beauty look I like, then click "Save as My Beauty Profile".
5. After I tell you I've saved it, run talkbeauty profile show default to confirm the profile was saved.
   From now on, whenever I send you a raw talking-head clip, first run talkbeauty apply <raw.mp4> <beauty.mp4> to apply my saved beauty settings, then continue with the rest of the edit.
```

> If you already told your AI where the video is, it will fill in `<my_talking_head_video.mp4>` for you.

---

## ✨ 3-step workflow

| Step | Who | What happens |
| --- | --- | --- |
| **1. AI installs it** | Your AI | `git clone` + `pip install .`. The face model is bundled, so it works offline. |
| **2. Tune and save in the browser** | You | `talkbeauty tune raw.mp4` opens the tuning page. Compare Before / After live, adjust the sliders, then click **"Save as My Beauty Profile"**. |
| **3. One-click apply from then on** | Your AI | Send your raw clip and say "beautify this". Your AI runs `talkbeauty apply raw.mp4 beauty.mp4` with your saved settings. |

---

## 📦 Install

Requires **Python ≥ 3.10** and **ffmpeg** (macOS: `brew install ffmpeg`; Ubuntu/Debian: `sudo apt install ffmpeg`).

```bash
git clone https://github.com/xiaoxiaostudy/talkbeauty.git
cd talkbeauty
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .
talkbeauty --help
```

Or install directly from GitHub:

```bash
pip install "git+https://github.com/xiaoxiaostudy/talkbeauty.git"
```

The MediaPipe face-landmark model `face_landmarker.task` (~3.7 MB) is bundled in `src/talkbeauty/models/`, so nothing is downloaded at runtime.

---

## 🎛 Visual tuning page: `talkbeauty tune`

```bash
talkbeauty tune my_video.mp4                # opens http://127.0.0.1:8765/
talkbeauty tune my_video.mp4 --lang en      # UI language: auto (default) | en | zh
talkbeauty tune my_video.mp4 --port 9000    # choose a port
talkbeauty tune photo.jpg --no-browser     # a screenshot works too; don't open a browser
talkbeauty tune                            # start empty, then drop a video/image onto the page
```

- **Language toggle**: use the **EN / 中文** switch in the top-right corner. By default the page follows your browser language (Chinese browsers get 中文, everything else gets English), and your choice is remembered. `--lang en` or `--lang zh` sets the starting language explicitly.
- **Representative frames**: 5 frames are sampled across the clip (Start / Early / Mid / Late / End, preferring frames with a detected face) so you can check the look under different lighting. You can also drag a local image or short video onto the page.
- **Before / After split slider**: drag the vertical divider to compare the original (left) with the beautified result (right), or switch between Before / Split / After views. The preview refreshes about 0.1 s after you move a slider.
- **Quick presets**: Natural Clear `natural`, Warm Creator `warm`, Cool Minimal `cool`, Low-light Bright `bright`.
- **✨ AI Auto-Tune**: analyzes brightness, color temperature, skin shine and blemishes, fills in recommended starting values, and explains why in English or Chinese.
- **7 main sliders with live values**:

| Slider | Parameter | Range |
| --- | --- | --- |
| Smooth | `smooth` | 0.0 – 1.0 |
| Blemish | `blemish` | 0.0 – 1.0 |
| Deshine | `deshine` | 0.0 – 1.0 |
| Whiten | `whiten` | 0.0 – 1.0 |
| Tone (color temperature) | `warmth` (negative = cooler, positive = warmer) | -1.0 – 1.0 |
| Slim | `slim` | 0.0 – 0.5 |
| Eye | `eye` | 0.0 – 0.5 |

  **Advanced grading** adds exposure `exposure`, skin evenness `tone`, contrast `contrast`, saturation `saturation`, and "Protect glasses frames".
- **💾 Save as My Beauty Profile**: type a profile name (default `default`) and click Save. It writes `~/.talkbeauty/profiles/<name>.json` and shows the one-line command to reuse it: `talkbeauty apply input.mp4 output.mp4`.

The tuning server only listens on `127.0.0.1`. Press `Ctrl+C` to stop it.

---

## 💾 Profiles and one-click apply

Profiles live in `~/.talkbeauty/`:

```text
~/.talkbeauty/config.json            # which profile is the default
~/.talkbeauty/profiles/default.json  # your personal beauty settings
~/.talkbeauty/profiles/<name>.json   # additional named profiles (e.g. studio, outdoor)
```

(Set `TALKBEAUTY_HOME` to store them somewhere else.)

```bash
# Apply your default profile (the command your AI will use most)
talkbeauty apply raw.mp4 beauty.mp4

# Apply a named profile, or tweak one parameter for this clip
talkbeauty apply raw.mp4 beauty.mp4 --profile studio
talkbeauty apply raw.mp4 beauty.mp4 --deshine 0.65

# Manage profiles
talkbeauty profile list                       # list profiles and mark the default
talkbeauty profile show [name]                # print a profile's JSON parameters
talkbeauty profile save default --smooth 0.4 --deshine 0.55 --slim 0.15
talkbeauty profile save warm2 --preset warm   # create from a preset
talkbeauty profile save mine --from-json report.json   # create from an analyze report
talkbeauty profile set-default studio         # change the default profile
talkbeauty profile delete warm2
```

If no profile has been saved yet, `talkbeauty apply` stops and tells you to run `talkbeauty tune` first. You can also add `--fallback auto` (use AI auto-tuning) or `--fallback natural` (use the natural preset).

`process` accepts `--profile` too:

```bash
talkbeauty process raw.mp4 beauty.mp4 --profile default
```

---

## 🧠 Features

- **Smart face and skin mask**: a feathered skin mask built from MediaPipe's 478 face landmarks, covering the face and upper neck while protecting eyes, eyebrows, lips and nostrils (add `--exclude-glasses` to protect glasses frames).
- **Frequency-separated smoothing + blemish removal** (`--smooth`, `--blemish`): softens mid-frequency spots and uneven tone while keeping real skin texture, so it never looks plastic.
- **De-shine** (`--deshine`): finds bright, low-saturation glare on the forehead, nose bridge and cheeks and blends it back to the surrounding skin tone.
- **Brighten and even skin tone** (`--whiten`, `--tone`).
- **Subtle face slimming and eye enlargement with temporal stabilization** (`--slim`, `--eye`).
- **4 talking-head presets** (`--preset natural|warm|cool|bright`).
- **AI auto-analysis and tuning** (`analyze` and `process --auto`), with diagnostics in English (`--lang en`) or Chinese.
- **Lossless original audio**: outputs H.264 (`yuv420p`, `+faststart`) and copies the original AAC audio untouched.

### Presets

| Preset | Look |
| --- | --- |
| `natural` | Natural clear: light smoothing, de-shine, subtle brightening, natural skin tone (everyday default) |
| `warm` | Warm creator: soft warm light, fine texture, low-contrast cinematic feel |
| `cool` | Cool minimal: clean cool-white skin, crisp highlights, sharp contrast |
| `bright` | Low-light bright: for dim, yellowish indoor footage |

### AI auto-analysis

```bash
talkbeauty analyze raw.mp4 --out-json report.json --preview preview.jpg
talkbeauty analyze raw.mp4 --lang en     # English diagnostic reasons (Chinese by default)
talkbeauty process raw.mp4 clean.mp4 --auto
talkbeauty process raw.mp4 clean.mp4 --params report.json
talkbeauty process raw.mp4 clean.mp4 --preset natural --smooth 0.4 --deshine 0.5 --slim 0.15 --eye 0.1
talkbeauty presets
```

## CLI parameter reference

| Parameter | Range | Description |
| --- | --- | --- |
| `--preset` | `natural` / `warm` / `cool` / `bright` | Talking-head look presets |
| `--smooth` | `0.0 .. 1.0` | Frequency-separated skin smoothing (keeps texture) |
| `--blemish` | `0.0 .. 1.0` | Blemish / redness spot suppression |
| `--deshine` | `0.0 .. 1.0` | De-shine for T-zone / forehead / nose bridge |
| `--whiten` | `0.0 .. 1.0` | Gentle skin brightening |
| `--tone` | `0.0 .. 1.0` | Skin tone evening |
| `--slim` | `0.0 .. 1.0` | Subtle face slimming (temporally stabilized) |
| `--eye` | `0.0 .. 1.0` | Subtle eye enlargement (temporally stabilized) |
| `--exposure` | `-1.0 .. 1.0` | Global exposure |
| `--warmth` | `-1.0 .. 1.0` | Global color temperature (negative = cooler, positive = warmer) |
| `--contrast` | `-1.0 .. 1.0` | Global contrast |
| `--saturation` | `-1.0 .. 1.0` | Global saturation |
| `--exclude-glasses` | flag | Extra protection around glasses frames and nose bridge |

## For AI agents

See [SKILL.md](SKILL.md) (English + 中文).

## License

[MIT](LICENSE) © 2026 Xiaoxiao Wang
