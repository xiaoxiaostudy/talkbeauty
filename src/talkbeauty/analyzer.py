"""AI Auto-Tuning analyzer: sample talking-head frames, compute objective skin metrics,
recommend preset + tuned BeautyParams + Chinese diagnosis, and render Before/After preview.jpg.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .beauty import apply_face_beauty
from .color import apply_color_grade
from .config import BeautyParams, PRESET_DESCRIPTIONS, get_preset

PRESET_DESCRIPTIONS_EN: Dict[str, str] = {
    "natural": "Natural clear: light smoothing + de-shine + subtle brightening + natural skin tone (everyday default)",
    "warm": "Warm knowledge-creator: soft warm light + fine texture + low-contrast cinematic feel",
    "cool": "Cool minimal: clean cool-white skin + crisp highlights + sharp contrast",
    "bright": "Brighten in low light: designed for dim, yellowish indoor footage",
}


def preset_description(name: str, lang: str = "zh") -> str:
    if normalize_lang(lang) == "en":
        return PRESET_DESCRIPTIONS_EN.get(name, PRESET_DESCRIPTIONS.get(name, ""))
    return PRESET_DESCRIPTIONS.get(name, "")
from .landmarks import FaceTracker
from .masks import build_skin_mask, compute_face_roi


@dataclass
class FrameMetrics:
    frame_index: int
    timestamp_sec: float
    face_width_ratio: float
    face_luma: float          # 0..255 (ideal talking-head ~138..168)
    color_temp_bias: float    # >0 warm/yellow cast, <0 cool/blue cast
    shine_ratio: float        # 0..1 fraction of skin pixels with specular glare
    blemish_score: float      # 0..1 mid-frequency skin variance / spot intensity
    contrast_score: float     # 0..1 normalized luminance std dev


def _measure_frame(
    frame_bgr: np.ndarray,
    pts: np.ndarray,
    frame_index: int,
    timestamp_sec: float,
) -> Optional[FrameMetrics]:
    h, w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = compute_face_roi(pts, h, w)
    if x2 - x1 < 24 or y2 - y1 < 24:
        return None

    roi = frame_bgr[y1:y2, x1:x2]
    pts_roi = pts.copy()
    pts_roi[:, 0] -= x1
    pts_roi[:, 1] -= y1

    face_w = float(np.max(pts_roi[:, 0]) - np.min(pts_roi[:, 0]))
    skin_mask = build_skin_mask(roi, pts_roi, exclude_glasses=False)
    valid = skin_mask > 0.45
    n_valid = int(np.count_nonzero(valid))
    if n_valid < 80:
        return None

    lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_ch, a_ch, b_ch = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]
    face_luma = float(np.mean(l_ch[valid]))

    # Natural balanced skin Lab b* is typically ~139..144; >146 indicates warm/yellow cast
    mean_b = float(np.mean(b_ch[valid]))
    color_temp_bias = float(np.clip((mean_b - 142.0) / 18.0, -1.0, 1.0))

    # Specular shine ratio
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV).astype(np.float32)
    s_ch, v_ch = hsv[:, :, 1], hsv[:, :, 2]
    v_p75 = float(np.percentile(v_ch[valid], 75))
    s_med = float(np.median(s_ch[valid]))
    v_thresh = max(150.0, v_p75 + 8.0)
    is_shine = (v_ch > v_thresh) & (s_ch < s_med + 10.0) & valid
    shine_ratio = float(np.count_nonzero(is_shine)) / float(n_valid)

    # Mid-frequency blemish / unevenness score
    k_med = max(5, min(19, int(round(face_w * 0.055)) | 1))
    l_med = cv2.medianBlur(l_ch.astype(np.uint8), k_med).astype(np.float32)
    a_med = cv2.medianBlur(a_ch.astype(np.uint8), k_med).astype(np.float32)
    l_diff = np.maximum(0.0, l_med - l_ch)[valid]
    a_diff = np.maximum(0.0, a_ch - a_med)[valid]
    raw_blemish = float(np.mean(l_diff) / 8.0 + np.mean(a_diff) / 4.5)
    blemish_score = float(np.clip(raw_blemish, 0.0, 1.0))

    # Contrast score on face + full frame
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    contrast_score = float(np.clip(np.std(gray) / 72.0, 0.0, 1.0))

    return FrameMetrics(
        frame_index=frame_index,
        timestamp_sec=round(timestamp_sec, 2),
        face_width_ratio=round(face_w / max(1.0, float(w)), 4),
        face_luma=round(face_luma, 2),
        color_temp_bias=round(color_temp_bias, 4),
        shine_ratio=round(shine_ratio, 4),
        blemish_score=round(blemish_score, 4),
        contrast_score=round(contrast_score, 4),
    )


def normalize_lang(lang: Optional[str]) -> str:
    """Return 'en' or 'zh' (default zh for backward compatibility)."""
    if not lang:
        return "zh"
    lang = str(lang).strip().lower()
    return "en" if lang.startswith("en") else "zh"


def _recommend_params(
    avg: Dict[str, float],
    lang: str = "zh",
) -> Tuple[str, BeautyParams, List[str]]:
    lang = normalize_lang(lang)
    en = lang == "en"
    luma = avg["face_luma"]
    temp = avg["color_temp_bias"]
    shine = avg["shine_ratio"]
    blemish = avg["blemish_score"]
    contrast = avg["contrast_score"]

    diagnosis: List[str] = []

    # 1. Choose base preset
    if luma < 122.0:
        preset_name = "bright"
        diagnosis.append(
            f"Face looks underexposed (face_luma={luma:.1f}/255); using the bright preset to lift shadows and add vitality."
            if en else f"人脸亮度偏暗 (face_luma={luma:.1f}/255)，选用 bright 预设提气色并拉亮暗部。"
        )
    elif temp > 0.28 and luma >= 132.0:
        preset_name = "cool"
        diagnosis.append(
            f"Indoor light is warm/yellow (color_temp_bias={temp:+.2f}); using the cool preset to neutralize the yellow cast."
            if en else f"室内光线偏黄暖 (color_temp_bias={temp:+.2f})，选用 cool 预设中和黄气。"
        )
    elif temp < -0.22:
        preset_name = "warm"
        diagnosis.append(
            f"The image leans cool (color_temp_bias={temp:+.2f}); using the warm preset for a softer, warmer tone."
            if en else f"画面色调偏冷 (color_temp_bias={temp:+.2f})，选用 warm 预设增加柔和暖调。"
        )
    else:
        preset_name = "natural"
        diagnosis.append(
            f"Lighting and skin tone are well balanced (face_luma={luma:.1f}, temp={temp:+.2f}); using the natural clear preset."
            if en else f"原片光线与肤色整体均衡 (face_luma={luma:.1f}, temp={temp:+.2f})，选用 natural 清透预设。"
        )

    base = get_preset(preset_name)
    overrides: Dict[str, Any] = {}

    # 2. Fine-tune exposure
    target_luma = 152.0
    luma_gap = (target_luma - luma) / 110.0
    tuned_exp = float(np.clip(luma_gap * 0.65, -0.18, 0.36))
    overrides["exposure"] = round(tuned_exp, 3)
    if tuned_exp >= 0.12:
        diagnosis.append(
            f"Raising exposure to {tuned_exp:+.2f} for a brighter, clearer face."
            if en else f"提高曝光 exposure={tuned_exp:+.2f}，让面部更通透。"
        )
    elif tuned_exp <= -0.08:
        diagnosis.append(
            f"Slightly overexposed; easing exposure back to {tuned_exp:+.2f} to protect highlights."
            if en else f"原片略过曝，轻微回调 exposure={tuned_exp:+.2f} 防止高光溢出。"
        )

    # 3. Fine-tune warmth
    tuned_warmth = float(np.clip(-temp * 0.38, -0.24, 0.22))
    overrides["warmth"] = round(tuned_warmth, 3)
    if abs(tuned_warmth) >= 0.06:
        if en:
            direction = "slightly cooler to remove yellow" if tuned_warmth < 0 else "slightly warmer for a healthier look"
            diagnosis.append(f"Fine-tuning color temperature: warmth={tuned_warmth:+.2f} ({direction}).")
        else:
            direction = "微冷调去黄" if tuned_warmth < 0 else "微暖调提气色"
            diagnosis.append(f"色温微调 warmth={tuned_warmth:+.2f}（{direction}）。")

    # 4. Fine-tune deshine
    if shine >= 0.09:
        tuned_deshine = float(np.clip(0.45 + (shine - 0.09) * 2.2, 0.45, 0.78))
        diagnosis.append(
            f"Noticeable specular shine on the face (shine_ratio={shine:.2%}); strengthening de-shine to deshine={tuned_deshine:.2f}."
            if en else f"检测到面部明显高光反光 (shine_ratio={shine:.2%})，加强去油光 deshine={tuned_deshine:.2f}。"
        )
    elif shine >= 0.035:
        tuned_deshine = float(np.clip(0.32 + (shine - 0.035) * 2.2, 0.32, 0.50))
        diagnosis.append(
            f"Mild shine in the T-zone (shine_ratio={shine:.2%}); applying moderate de-shine, deshine={tuned_deshine:.2f}."
            if en else f"T 区轻度油光 (shine_ratio={shine:.2%})，设置适度去油光 deshine={tuned_deshine:.2f}。"
        )
    else:
        tuned_deshine = 0.25
        diagnosis.append(
            f"Little facial shine (shine_ratio={shine:.2%}); keeping light de-shine, deshine={tuned_deshine:.2f}."
            if en else f"面部反光较少 (shine_ratio={shine:.2%})，保持轻度 deshine={tuned_deshine:.2f}。"
        )
    overrides["deshine"] = round(tuned_deshine, 3)

    # 5. Fine-tune smooth & blemish (bounded so skin stays natural, never plastic)
    tuned_blemish = float(np.clip(0.22 + blemish * 0.48, 0.22, 0.62))
    tuned_smooth = float(np.clip(0.28 + blemish * 0.38, 0.28, 0.56))
    overrides["blemish"] = round(tuned_blemish, 3)
    overrides["smooth"] = round(tuned_smooth, 3)
    diagnosis.append(
        (
            f"Mid-frequency skin blemish score is {blemish:.2f}; matching natural smoothing smooth={tuned_smooth:.2f} "
            f"and blemish removal blemish={tuned_blemish:.2f} (skin texture preserved)."
        )
        if en else
        f"皮肤中频瑕疵度 blemish_score={blemish:.2f}，匹配自然磨皮 smooth={tuned_smooth:.2f}、去痘去瑕 blemish={tuned_blemish:.2f}（保留皮肤纹理）。"
    )

    # 6. Whiten & tone
    tuned_whiten = float(np.clip(0.12 + max(0.0, (148.0 - luma) / 220.0), 0.12, 0.28))
    tuned_tone = float(np.clip(0.18 + blemish * 0.25, 0.18, 0.38))
    overrides["whiten"] = round(tuned_whiten, 3)
    overrides["tone"] = round(tuned_tone, 3)

    # 7. Contrast
    if contrast < 0.45:
        tuned_contrast = 0.10
        diagnosis.append(
            f"Contrast is flat (contrast_score={contrast:.2f}); nudging contrast to +0.10 for more depth."
            if en else f"原片对比度偏灰平 (contrast_score={contrast:.2f})，微提 contrast=+0.10 增强立体感。"
        )
    elif contrast > 0.82:
        tuned_contrast = -0.06
        diagnosis.append(
            f"Contrast is quite strong (contrast_score={contrast:.2f}); softening contrast to -0.06."
            if en else f"原片明暗反差较大 (contrast_score={contrast:.2f})，柔化 contrast=-0.06。"
        )
    else:
        tuned_contrast = base.contrast
    overrides["contrast"] = round(tuned_contrast, 3)

    # Keep slim & eye subtle and natural by default
    overrides["slim"] = base.slim
    overrides["eye"] = base.eye

    params = base.with_overrides(overrides)
    return preset_name, params, diagnosis


def _render_preview(
    before_bgr: np.ndarray,
    after_bgr: np.ndarray,
    pts: np.ndarray,
    params: BeautyParams,
    out_path: str | Path,
) -> Path:
    """Render side-by-side Before/After comparison + 1:1 zoomed Face Detail strip with ASCII param overlay."""
    h, w = before_bgr.shape[:2]
    # Target each full panel width <= 900px so combined preview is crisp and compact
    panel_w = min(w, 860)
    scale = panel_w / float(w)
    panel_h = int(round(h * scale))

    b_panel = cv2.resize(before_bgr, (panel_w, panel_h), interpolation=cv2.INTER_AREA)
    a_panel = cv2.resize(after_bgr, (panel_w, panel_h), interpolation=cv2.INTER_AREA)

    # Extract zoomed face comparison (Before vs After)
    x1, y1, x2, y2 = compute_face_roi(pts, h, w, pad_ratio=0.35)
    b_face = before_bgr[y1:y2, x1:x2]
    a_face = after_bgr[y1:y2, x1:x2]

    zoom_h = min(420, max(240, int(panel_h * 0.65)))
    face_aspect = max(0.5, (x2 - x1) / max(1.0, float(y2 - y1)))
    zoom_w = min(panel_w, int(round(zoom_h * face_aspect)))
    b_face_r = cv2.resize(b_face, (zoom_w, zoom_h), interpolation=cv2.INTER_CUBIC)
    a_face_r = cv2.resize(a_face, (zoom_w, zoom_h), interpolation=cv2.INTER_CUBIC)

    # Center face crops inside panel_w boxes on dark background
    b_zoom_box = np.full((zoom_h, panel_w, 3), 24, dtype=np.uint8)
    a_zoom_box = np.full((zoom_h, panel_w, 3), 24, dtype=np.uint8)
    x_off = (panel_w - zoom_w) // 2
    b_zoom_box[:, x_off : x_off + zoom_w] = b_face_r
    a_zoom_box[:, x_off : x_off + zoom_w] = a_face_r

    divider = np.full((panel_h, 4, 3), 220, dtype=np.uint8)
    top_row = np.hstack([b_panel, divider, a_panel])

    z_div = np.full((zoom_h, 4, 3), 220, dtype=np.uint8)
    bot_row = np.hstack([b_zoom_box, z_div, a_zoom_box])

    total_w = top_row.shape[1]
    header_h = 68
    header = np.full((header_h, total_w, 3), 20, dtype=np.uint8)
    sep_bar = np.full((4, total_w, 3), 80, dtype=np.uint8)

    font = cv2.FONT_HERSHEY_SIMPLEX
    line1 = f"talkbeauty AUTO PREVIEW  |  preset={params.preset}  |  LEFT: BEFORE   RIGHT: AFTER"
    line2 = (
        f"smooth={params.smooth:.2f}  blemish={params.blemish:.2f}  deshine={params.deshine:.2f}  "
        f"whiten={params.whiten:.2f}  tone={params.tone:.2f}  slim={params.slim:.2f}  eye={params.eye:.2f}  |  "
        f"exp={params.exposure:+.2f}  warmth={params.warmth:+.2f}  con={params.contrast:+.2f}  sat={params.saturation:+.2f}"
    )

    f_scale1 = min(0.70, total_w / 1450.0)
    f_scale2 = min(0.55, total_w / 2050.0)
    cv2.putText(header, line1, (16, 28), font, f_scale1, (245, 245, 245), 1, cv2.LINE_AA)
    cv2.putText(header, line2, (16, 54), font, f_scale2, (150, 225, 180), 1, cv2.LINE_AA)

    # Corner badges on panels
    cv2.rectangle(top_row, (12, 12), (125, 40), (20, 20, 20), -1)
    cv2.putText(top_row, "BEFORE", (22, 32), font, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.rectangle(top_row, (panel_w + 16, 12), (panel_w + 135, 40), (25, 90, 55), -1)
    cv2.putText(top_row, "AFTER", (panel_w + 28, 32), font, 0.6, (255, 255, 255), 1, cv2.LINE_AA)

    cv2.rectangle(bot_row, (12, 10), (195, 36), (20, 20, 20), -1)
    cv2.putText(bot_row, "FACE DETAIL BEFORE", (18, 29), font, 0.48, (230, 230, 230), 1, cv2.LINE_AA)
    cv2.rectangle(bot_row, (panel_w + 16, 10), (panel_w + 195, 36), (25, 90, 55), -1)
    cv2.putText(bot_row, "FACE DETAIL AFTER", (panel_w + 22, 29), font, 0.48, (230, 230, 230), 1, cv2.LINE_AA)

    canvas = np.vstack([header, top_row, sep_bar, bot_row])
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_p), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 93])
    return out_p


def analyze_video(
    input_path: str | Path,
    num_samples: int = 5,
    out_json: Optional[str | Path] = None,
    preview_path: Optional[str | Path] = None,
    overrides: Optional[Dict[str, Any]] = None,
    model_path: Optional[str | Path] = None,
    lang: str = "zh",
) -> Dict[str, Any]:
    """Sample frames from input video, measure skin metrics, recommend tuned params & render preview."""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {in_path}")

    cap = cv2.VideoCapture(str(in_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {in_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration_sec = round(total_frames / fps, 2) if total_frames > 0 else 0.0

    # Evenly sample across [8%, 92%] of the video
    if total_frames <= num_samples:
        sample_indices = list(range(max(1, total_frames)))
    else:
        start_f = int(total_frames * 0.08)
        end_f = max(start_f + 1, int(total_frames * 0.92))
        sample_indices = [int(round(x)) for x in np.linspace(start_f, end_f, num_samples)]

    metrics_list: List[FrameMetrics] = []
    best_frame: Optional[np.ndarray] = None
    best_pts: Optional[np.ndarray] = None
    best_score: float = -1.0

    with FaceTracker(model_path=model_path, smooth_temporal=False) as tracker:
        for idx in sample_indices:
            # Try exact frame, then slight offsets if speaker blinked/turned away
            found = False
            for offset in (0, 12, -12, 25, -25):
                target = max(0, min(max(0, total_frames - 1), idx + offset))
                cap.set(cv2.CAP_PROP_POS_FRAMES, target)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                pts = tracker.detect(frame)
                if pts is None:
                    continue
                m = _measure_frame(frame, pts, target, target / fps)
                if m is None:
                    continue
                metrics_list.append(m)
                # Prefer larger, well-centered face for preview image
                if m.face_width_ratio > best_score:
                    best_score = m.face_width_ratio
                    best_frame = frame.copy()
                    best_pts = pts.copy()
                found = True
                break
            if not found:
                continue

    cap.release()

    if not metrics_list:
        # Fallback if no face detected in sampled frames
        params = get_preset("natural")
        if overrides:
            params = params.with_overrides(overrides)
        report: Dict[str, Any] = {
            "input": str(in_path),
            "video_info": {
                "width": width,
                "height": height,
                "fps": round(fps, 3),
                "total_frames": total_frames,
                "duration_sec": duration_sec,
            },
            "faces_sampled": 0,
            "metrics": {},
            "recommended_preset": "natural",
            "preset_description": preset_description("natural", lang),
            "params": params.to_dict(),
            "diagnosis": [
                "No clear frontal face was detected in the sampled frames; falling back to the default light natural settings."
                if normalize_lang(lang) == "en"
                else "抽样帧中未检测到清晰正脸，已回退到默认 natural 轻度参数。"
            ],
            "lang": normalize_lang(lang),
            "preview_path": None,
        }
    else:
        avg_metrics = {
            "face_luma": round(float(np.mean([m.face_luma for m in metrics_list])), 2),
            "color_temp_bias": round(float(np.mean([m.color_temp_bias for m in metrics_list])), 4),
            "shine_ratio": round(float(np.mean([m.shine_ratio for m in metrics_list])), 4),
            "blemish_score": round(float(np.mean([m.blemish_score for m in metrics_list])), 4),
            "contrast_score": round(float(np.mean([m.contrast_score for m in metrics_list])), 4),
            "face_width_ratio": round(float(np.mean([m.face_width_ratio for m in metrics_list])), 4),
        }
        preset_name, params, diagnosis = _recommend_params(avg_metrics, lang=lang)
        if overrides:
            params = params.with_overrides(overrides)

        saved_preview: Optional[str] = None
        if preview_path and best_frame is not None and best_pts is not None:
            after = apply_face_beauty(best_frame, best_pts, params)
            after = apply_color_grade(after, params)
            saved_preview = str(_render_preview(best_frame, after, best_pts, params, preview_path))

        report = {
            "input": str(in_path),
            "video_info": {
                "width": width,
                "height": height,
                "fps": round(fps, 3),
                "total_frames": total_frames,
                "duration_sec": duration_sec,
            },
            "faces_sampled": len(metrics_list),
            "metrics": avg_metrics,
            "recommended_preset": preset_name,
            "preset_description": preset_description(preset_name, lang),
            "lang": normalize_lang(lang),
            "params": params.to_dict(),
            "diagnosis": diagnosis,
            "preview_path": saved_preview,
        }

    if out_json:
        jp = Path(out_json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    return report
