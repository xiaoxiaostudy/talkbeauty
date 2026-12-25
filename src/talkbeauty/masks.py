"""Smooth feathered skin masking excluding eyes, eyebrows, lips, nostrils, and optional glasses."""

from __future__ import annotations

from typing import Tuple

import cv2
import numpy as np

from .landmarks import (
    FACE_OVAL,
    LEFT_EYE,
    RIGHT_EYE,
    LEFT_EYEBROW,
    RIGHT_EYEBROW,
    LIPS_OUTER,
    LEFT_NOSTRIL,
    RIGHT_NOSTRIL,
    NOSE_BRIDGE_IDX,
)


def compute_face_roi(
    pts: np.ndarray,
    frame_h: int,
    frame_w: int,
    pad_ratio: float = 0.28,
) -> Tuple[int, int, int, int]:
    """Return padded (x1, y1, x2, y2) ROI around the detected face for fast local processing."""
    x_min = float(np.min(pts[:, 0]))
    x_max = float(np.max(pts[:, 0]))
    y_min = float(np.min(pts[:, 1]))
    y_max = float(np.max(pts[:, 1]))

    fw = max(16.0, x_max - x_min)
    fh = max(16.0, y_max - y_min)

    x1 = max(0, int(np.floor(x_min - fw * pad_ratio)))
    x2 = min(frame_w, int(np.ceil(x_max + fw * pad_ratio)))
    y1 = max(0, int(np.floor(y_min - fh * (pad_ratio * 0.9))))
    # Extra bottom padding for chin & upper neck continuity
    y2 = min(frame_h, int(np.ceil(y_max + fh * (pad_ratio + 0.18))))
    return x1, y1, x2, y2


def _ycrcb_skin_prior(roi_bgr: np.ndarray) -> np.ndarray:
    """Soft skin-color probability map in [0, 1] using YCrCb chromaticity."""
    ycrcb = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    y = ycrcb[:, :, 0]
    cr = ycrcb[:, :, 1]
    cb = ycrcb[:, :, 2]

    # Broad inclusive skin chromaticity envelope (works across warm/cool lighting & skin tones)
    cr_dist = np.maximum(0.0, np.maximum(128.0 - cr, cr - 180.0)) / 14.0
    cb_dist = np.maximum(0.0, np.maximum(72.0 - cb, cb - 135.0)) / 14.0
    y_dist = np.maximum(0.0, 28.0 - y) / 20.0

    prob = np.exp(-0.5 * (cr_dist**2 + cb_dist**2 + y_dist**2))
    return np.clip(prob, 0.0, 1.0).astype(np.float32)


def _fill_poly(mask: np.ndarray, pts_roi: np.ndarray, indices: list[int], value: float) -> None:
    poly = np.round(pts_roi[indices]).astype(np.int32)
    cv2.fillPoly(mask, [poly], value)


def build_skin_mask(
    roi_bgr: np.ndarray,
    pts_roi: np.ndarray,
    exclude_glasses: bool = False,
) -> np.ndarray:
    """Build a float32 [0, 1] feathered skin mask inside the ROI.

    Covers face oval + upper neck (skin-gated) while strictly excluding:
    - eyes (and eyelashes)
    - eyebrows
    - lips (and teeth)
    - nostrils
    - optional glasses rims & bridge
    """
    rh, rw = roi_bgr.shape[:2]
    face_w = max(20.0, float(np.max(pts_roi[:, 0]) - np.min(pts_roi[:, 0])))
    face_h = max(20.0, float(np.max(pts_roi[:, 1]) - np.min(pts_roi[:, 1])))

    # 1. Base face oval
    face_mask = np.zeros((rh, rw), dtype=np.float32)
    _fill_poly(face_mask, pts_roi, FACE_OVAL, 1.0)

    # 2. Gentle upper neck extension below jaw (strictly gated by skin prior)
    neck_mask = np.zeros((rh, rw), dtype=np.float32)
    jaw_indices = [172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397]
    jaw_pts = pts_roi[jaw_indices].copy()
    neck_drop = face_h * 0.22
    lower_neck = jaw_pts[::-1].copy()
    lower_neck[:, 1] = np.minimum(rh - 1, lower_neck[:, 1] + neck_drop)
    # Narrow slightly toward bottom of neck
    cx = float(np.mean(jaw_pts[:, 0]))
    lower_neck[:, 0] = cx + (lower_neck[:, 0] - cx) * 0.78
    neck_poly = np.round(np.vstack([jaw_pts, lower_neck])).astype(np.int32)
    cv2.fillPoly(neck_mask, [neck_poly], 1.0)

    skin_prior = _ycrcb_skin_prior(roi_bgr)
    # Inside face oval, allow shadowed skin (floor 0.35) while attenuating dark hair/rims
    face_weighted = face_mask * (0.35 + 0.65 * skin_prior)
    # On neck, require strong skin probability so collars/backgrounds stay untouched
    neck_weighted = neck_mask * np.clip((skin_prior - 0.35) / 0.45, 0.0, 1.0) * 0.85

    mask = np.maximum(face_weighted, neck_weighted)

    # 3. Build strict exclusion mask for sharp facial features
    excl = np.zeros((rh, rw), dtype=np.float32)
    _fill_poly(excl, pts_roi, LEFT_EYE, 1.0)
    _fill_poly(excl, pts_roi, RIGHT_EYE, 1.0)
    _fill_poly(excl, pts_roi, LEFT_EYEBROW, 1.0)
    _fill_poly(excl, pts_roi, RIGHT_EYEBROW, 1.0)
    _fill_poly(excl, pts_roi, LIPS_OUTER, 1.0)
    _fill_poly(excl, pts_roi, LEFT_NOSTRIL, 1.0)
    _fill_poly(excl, pts_roi, RIGHT_NOSTRIL, 1.0)

    # Dilate exclusions proportionally to face size so lashes, lip borders & brows stay razor sharp
    k_dil = max(3, int(round(face_w * 0.035)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_dil, k_dil))
    excl = cv2.dilate(excl, kernel, iterations=1)

    if exclude_glasses:
        glasses_excl = np.zeros((rh, rw), dtype=np.float32)
        for eye_idx in (LEFT_EYE, RIGHT_EYE):
            eye_pts = pts_roi[eye_idx]
            center = np.mean(eye_pts, axis=0)
            rx = int(max(6, (np.max(eye_pts[:, 0]) - np.min(eye_pts[:, 0])) * 0.95))
            ry = int(max(5, (np.max(eye_pts[:, 1]) - np.min(eye_pts[:, 1])) * 1.45))
            cv2.ellipse(
                glasses_excl,
                (int(round(center[0])), int(round(center[1]))),
                (rx, ry),
                0, 0, 360, 1.0, -1,
            )
        bridge = pts_roi[NOSE_BRIDGE_IDX]
        cv2.circle(
            glasses_excl,
            (int(round(bridge[0])), int(round(bridge[1]))),
            max(4, int(round(face_w * 0.055))),
            1.0,
            -1,
        )
        excl = np.maximum(excl, glasses_excl)

    # Feather both outer mask and exclusion mask smoothly
    k_blur_outer = max(5, int(round(face_w * 0.06)) | 1)
    k_blur_excl = max(3, int(round(face_w * 0.03)) | 1)
    mask = cv2.GaussianBlur(mask, (k_blur_outer, k_blur_outer), 0)
    excl = cv2.GaussianBlur(excl, (k_blur_excl, k_blur_excl), 0)

    final_mask = np.clip(mask * (1.0 - excl), 0.0, 1.0)
    return final_mask.astype(np.float32)
