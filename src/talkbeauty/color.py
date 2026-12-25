"""Fast global talking-head color grading (exposure, warmth, contrast, saturation)."""

from __future__ import annotations

import cv2
import numpy as np

from .config import BeautyParams


def apply_color_grade(frame_bgr: np.ndarray, params: BeautyParams) -> np.ndarray:
    """Apply natural, highlight-safe global color grading to a BGR frame."""
    exp = float(params.exposure)
    warm = float(params.warmth)
    con = float(params.contrast)
    sat = float(params.saturation)

    if abs(exp) < 1e-4 and abs(warm) < 1e-4 and abs(con) < 1e-4 and abs(sat) < 1e-4:
        return frame_bgr

    img = frame_bgr.astype(np.float32) / 255.0

    # 1. Exposure with smooth filmic highlight protection
    if abs(exp) >= 1e-4:
        # exp in [-1, 1] maps to gentle gamma/gain shift suitable for talking-head lighting
        gamma = 1.0 / (1.0 + exp * 0.45) if exp > 0 else 1.0 + abs(exp) * 0.55
        img = np.power(np.clip(img, 0.0, 1.0), gamma)
        if exp > 0:
            # Subtle shadow lift without washing out blacks
            img = img + (exp * 0.04) * (1.0 - img)

    # 2. Warmth (balanced R/B channel shift preserving luminance)
    if abs(warm) >= 1e-4:
        shift = warm * 0.12
        img[:, :, 2] = np.clip(img[:, :, 2] * (1.0 + shift), 0.0, 1.0)         # R
        img[:, :, 1] = np.clip(img[:, :, 1] * (1.0 + shift * 0.15), 0.0, 1.0)  # G
        img[:, :, 0] = np.clip(img[:, :, 0] * (1.0 - shift * 0.95), 0.0, 1.0)  # B

    # 3. Gentle S-curve contrast
    if abs(con) >= 1e-4:
        # Pivot around mid-gray 0.5
        pivot = 0.5
        factor = 1.0 + con * 0.35
        img = np.clip((img - pivot) * factor + pivot, 0.0, 1.0)

    out_bgr = np.clip(img * 255.0, 0.0, 255.0).astype(np.uint8)

    # 4. Vibrance-style saturation (protects already-saturated skin from turning orange)
    if abs(sat) >= 1e-4:
        hsv = cv2.cvtColor(out_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
        s = hsv[:, :, 1] / 255.0
        if sat > 0:
            s = s + (sat * 0.35) * s * (1.0 - s) * 2.2
        else:
            s = s * (1.0 + sat * 0.45)
        hsv[:, :, 1] = np.clip(s * 255.0, 0.0, 255.0)
        out_bgr = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)

    return out_bgr
