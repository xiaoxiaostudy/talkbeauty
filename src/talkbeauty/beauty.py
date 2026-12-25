"""Core talking-head face beauty operations (ROI-accelerated for fast CPU video processing)."""

from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .config import BeautyParams
from .landmarks import (
    LEFT_EYE,
    RIGHT_EYE,
    LEFT_JAW_SLIM,
    RIGHT_JAW_SLIM,
    NOSE_CENTER_IDX,
)
from .masks import build_skin_mask, compute_face_roi


def _odd(val: float, minimum: int = 3, maximum: int = 51) -> int:
    k = int(round(val))
    k = max(minimum, min(maximum, k))
    return k if k % 2 == 1 else k + 1


def _apply_blemish_removal(
    roi_bgr: np.ndarray,
    skin_mask: np.ndarray,
    face_w: float,
    strength: float,
) -> np.ndarray:
    if strength <= 1e-4:
        return roi_bgr

    k_med = _odd(face_w * 0.055, minimum=5, maximum=21)
    lab = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_ch, a_ch, b_ch = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]

    l_med = cv2.medianBlur(l_ch.astype(np.uint8), k_med).astype(np.float32)
    a_med = cv2.medianBlur(a_ch.astype(np.uint8), k_med).astype(np.float32)

    # Dark acne/blemish spots (lower L than local neighborhood) & red spots (higher a*)
    dark_spot = np.clip((l_med - l_ch - 4.0) / 14.0, 0.0, 1.0)
    red_spot = np.clip((a_ch - a_med - 2.2) / 9.0, 0.0, 1.0)
    spot_mask = np.maximum(dark_spot, red_spot) * skin_mask
    spot_mask = cv2.GaussianBlur(spot_mask, (5, 5), 0)

    # Preserve micro-texture so healed spots do not look smudged
    l_micro = l_ch - cv2.GaussianBlur(l_ch, (3, 3), 0)
    blend = np.clip(spot_mask * (strength * 0.85), 0.0, 0.85)

    l_out = l_ch * (1.0 - blend) + (l_med + l_micro * 0.45) * blend
    a_out = a_ch * (1.0 - blend) + a_med * blend

    out_lab = np.stack([np.clip(l_out, 0, 255), np.clip(a_out, 0, 255), b_ch], axis=-1).astype(np.uint8)
    return cv2.cvtColor(out_lab, cv2.COLOR_LAB2BGR)


def _apply_freq_smooth(
    roi_bgr: np.ndarray,
    skin_mask: np.ndarray,
    face_w: float,
    strength: float,
) -> np.ndarray:
    if strength <= 1e-4:
        return roi_bgr

    sigma_color = 20.0 + 30.0 * strength
    sigma_space = max(3.5, min(14.0, face_w * 0.032))
    low_freq = cv2.bilateralFilter(roi_bgr, d=0, sigmaColor=sigma_color, sigmaSpace=sigma_space).astype(np.float32)

    orig_f = roi_bgr.astype(np.float32)
    k_tex = _odd(face_w * 0.015, minimum=3, maximum=5)
    # High-frequency pores/micro-texture
    detail = orig_f - cv2.GaussianBlur(orig_f, (k_tex, k_tex), 0)
    texture_keep = 0.50 - 0.18 * strength
    smoothed = np.clip(low_freq + detail * texture_keep, 0.0, 255.0)

    alpha = (skin_mask * (strength * 0.78))[:, :, None]
    out = orig_f * (1.0 - alpha) + smoothed * alpha
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def _apply_deshine(
    roi_bgr: np.ndarray,
    skin_mask: np.ndarray,
    face_w: float,
    strength: float,
) -> np.ndarray:
    if strength <= 1e-4:
        return roi_bgr

    valid = skin_mask > 0.40
    if int(np.count_nonzero(valid)) < 64:
        return roi_bgr

    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    v_skin = v_ch[valid]
    s_skin = s_ch[valid]
    v_p75 = float(np.percentile(v_skin, 75))
    s_med = float(np.median(s_skin))

    # Specular highlights on oily skin: brighter than local skin AND desaturated
    v_thresh = max(150.0, v_p75 + 8.0)
    v_excess = np.clip((v_ch - v_thresh) / 42.0, 0.0, 1.0)
    s_drop = np.clip((s_med - s_ch + 16.0) / 40.0, 0.0, 1.0)
    shine_mask = v_excess * (0.35 + 0.65 * s_drop) * skin_mask

    k_blur = _odd(face_w * 0.04, minimum=5, maximum=21)
    shine_mask = cv2.GaussianBlur(shine_mask, (k_blur, k_blur), 0)

    # Local surrounding skin tone target
    k_bg = _odd(face_w * 0.14, minimum=11, maximum=45)
    v_local = cv2.GaussianBlur(v_ch, (k_bg, k_bg), 0)
    s_local = cv2.GaussianBlur(s_ch, (k_bg, k_bg), 0)

    target_v = np.minimum(v_ch, np.maximum(v_local * 0.96, v_p75))
    target_s = np.maximum(s_ch, np.minimum(s_local * 1.12, s_med * 1.15))

    blend = np.clip(shine_mask * (strength * 0.80), 0.0, 0.80)
    v_out = v_ch * (1.0 - blend) + target_v * blend
    s_out = s_ch * (1.0 - blend) + target_s * blend

    out_hsv = np.stack([h_ch, np.clip(s_out, 0, 255), np.clip(v_out, 0, 255)], axis=-1).astype(np.uint8)
    return cv2.cvtColor(out_hsv, cv2.COLOR_HSV2BGR)


def _apply_whiten_and_tone(
    roi_bgr: np.ndarray,
    skin_mask: np.ndarray,
    whiten: float,
    tone: float,
) -> np.ndarray:
    if whiten <= 1e-4 and tone <= 1e-4:
        return roi_bgr

    valid = skin_mask > 0.40
    if int(np.count_nonzero(valid)) < 64:
        return roi_bgr

    lab = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    l_ch, a_ch, b_ch = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]

    if whiten > 1e-4:
        # Highlight-protected brightening + gentle reduction of sallow yellow cast
        hl_protect = np.clip(1.0 - np.power(l_ch / 255.0, 1.7), 0.12, 1.0)
        l_ch = l_ch + (whiten * 14.0) * hl_protect * skin_mask
        b_ch = b_ch - (whiten * 2.6) * skin_mask

    if tone > 1e-4:
        # Pull uneven patchy redness / dullness gently toward face skin median
        a_med = float(np.median(a_ch[valid]))
        b_med = float(np.median(b_ch[valid]))
        pull = tone * 0.32 * skin_mask
        a_ch = a_ch + (a_med - a_ch) * pull
        b_ch = b_ch + (b_med - b_ch) * pull

    out_lab = np.stack(
        [np.clip(l_ch, 0, 255), np.clip(a_ch, 0, 255), np.clip(b_ch, 0, 255)],
        axis=-1,
    ).astype(np.uint8)
    return cv2.cvtColor(out_lab, cv2.COLOR_LAB2BGR)


def _apply_local_warp(
    roi_bgr: np.ndarray,
    pts_roi: np.ndarray,
    slim: float,
    eye: float,
) -> np.ndarray:
    if slim <= 1e-4 and eye <= 1e-4:
        return roi_bgr

    rh, rw = roi_bgr.shape[:2]
    face_w = max(20.0, float(np.max(pts_roi[:, 0]) - np.min(pts_roi[:, 0])))

    grid_y, grid_x = np.mgrid[0:rh, 0:rw].astype(np.float32)
    map_x = grid_x.copy()
    map_y = grid_y.copy()

    # 1. Subtle jawline & cheek slimming
    if slim > 1e-4:
        center = pts_roi[NOSE_CENTER_IDX]
        radius = face_w * 0.34
        r2_max = radius * radius
        # Capped max displacement (~3.2% of face width at slim=1.0) for zero background distortion
        max_shift = slim * face_w * 0.032

        for idx in LEFT_JAW_SLIM + RIGHT_JAW_SLIM:
            p = pts_roi[idx]
            vec = center - p
            norm = float(np.linalg.norm(vec))
            if norm < 1e-3:
                continue
            dx = (vec[0] / norm) * max_shift
            dy = (vec[1] / norm) * max_shift * 0.55

            # Bounding box slice for fast vectorized update
            x0 = max(0, int(p[0] - radius))
            x1 = min(rw, int(p[0] + radius) + 1)
            y0 = max(0, int(p[1] - radius))
            y1 = min(rh, int(p[1] + radius) + 1)
            if x1 <= x0 or y1 <= y0:
                continue

            sub_x = grid_x[y0:y1, x0:x1] - p[0]
            sub_y = grid_y[y0:y1, x0:x1] - p[1]
            r2 = sub_x * sub_x + sub_y * sub_y
            inside = r2 < r2_max
            if not np.any(inside):
                continue

            falloff = np.zeros_like(r2)
            t = 1.0 - (r2[inside] / r2_max)
            falloff[inside] = t * t

            # Inverse map pulls pixels inward toward center
            map_x[y0:y1, x0:x1] -= dx * falloff
            map_y[y0:y1, x0:x1] -= dy * falloff

    # 2. Subtle eye enlargement
    if eye > 1e-4:
        strength = eye * 0.14  # max ~14% radial expansion at eye=1.0
        for eye_indices in (LEFT_EYE, RIGHT_EYE):
            epts = pts_roi[eye_indices]
            ec = np.mean(epts, axis=0)
            eye_w = max(8.0, float(np.max(epts[:, 0]) - np.min(epts[:, 0])))
            radius = eye_w * 1.65
            r2_max = radius * radius

            x0 = max(0, int(ec[0] - radius))
            x1 = min(rw, int(ec[0] + radius) + 1)
            y0 = max(0, int(ec[1] - radius))
            y1 = min(rh, int(ec[1] + radius) + 1)
            if x1 <= x0 or y1 <= y0:
                continue

            sub_x = grid_x[y0:y1, x0:x1] - ec[0]
            sub_y = grid_y[y0:y1, x0:x1] - ec[1]
            r2 = sub_x * sub_x + sub_y * sub_y
            inside = r2 < r2_max
            if not np.any(inside):
                continue

            t = 1.0 - (r2[inside] / r2_max)
            scale = 1.0 - strength * (t * t)
            map_x[y0:y1, x0:x1][inside] = ec[0] + sub_x[inside] * scale
            map_y[y0:y1, x0:x1][inside] = ec[1] + sub_y[inside] * scale

    return cv2.remap(
        roi_bgr,
        map_x,
        map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REFLECT_101,
    )


def apply_face_beauty(
    frame_bgr: np.ndarray,
    pts: Optional[np.ndarray],
    params: BeautyParams,
) -> np.ndarray:
    """Apply all face-localized beauty effects to a BGR frame."""
    if pts is None:
        return frame_bgr

    h, w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = compute_face_roi(pts, h, w)
    if x2 - x1 < 24 or y2 - y1 < 24:
        return frame_bgr

    roi = frame_bgr[y1:y2, x1:x2].copy()
    pts_roi = pts.copy()
    pts_roi[:, 0] -= x1
    pts_roi[:, 1] -= y1

    face_w = max(20.0, float(np.max(pts_roi[:, 0]) - np.min(pts_roi[:, 0])))
    skin_mask = build_skin_mask(roi, pts_roi, exclude_glasses=params.exclude_glasses)

    roi = _apply_blemish_removal(roi, skin_mask, face_w, params.blemish)
    roi = _apply_freq_smooth(roi, skin_mask, face_w, params.smooth)
    roi = _apply_deshine(roi, skin_mask, face_w, params.deshine)
    roi = _apply_whiten_and_tone(roi, skin_mask, params.whiten, params.tone)
    roi = _apply_local_warp(roi, pts_roi, params.slim, params.eye)

    out = frame_bgr.copy()
    out[y1:y2, x1:x2] = roi
    return out
