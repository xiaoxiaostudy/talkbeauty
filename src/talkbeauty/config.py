"""Parameter schema, safe natural clamps, and talking-head presets."""

from __future__ import annotations

from dataclasses import dataclass, asdict, fields
import json
from pathlib import Path
from typing import Any, Dict, Optional


# Safe natural parameter bounds so output never looks plastic or alien
PARAM_BOUNDS: Dict[str, tuple[float, float]] = {
    "smooth": (0.0, 1.0),
    "blemish": (0.0, 1.0),
    "deshine": (0.0, 1.0),
    "whiten": (0.0, 1.0),
    "tone": (0.0, 1.0),
    "slim": (0.0, 1.0),
    "eye": (0.0, 1.0),
    "exposure": (-1.0, 1.0),
    "warmth": (-1.0, 1.0),
    "contrast": (-1.0, 1.0),
    "saturation": (-1.0, 1.0),
}


@dataclass
class BeautyParams:
    """Normalized beauty & color parameters for talking-head videos."""

    preset: str = "natural"
    smooth: float = 0.35
    blemish: float = 0.30
    deshine: float = 0.40
    whiten: float = 0.15
    tone: float = 0.20
    slim: float = 0.12
    eye: float = 0.10
    exposure: float = 0.05
    warmth: float = 0.02
    contrast: float = 0.05
    saturation: float = 0.04
    exclude_glasses: bool = False

    def clamp(self) -> "BeautyParams":
        """Return a copy with all numeric fields clamped to safe ranges."""
        data = asdict(self)
        for name, (lo, hi) in PARAM_BOUNDS.items():
            val = float(data[name])
            data[name] = round(max(lo, min(hi, val)), 4)
        data["exclude_glasses"] = bool(data["exclude_glasses"])
        return BeautyParams(**data)

    def with_overrides(self, overrides: Dict[str, Any]) -> "BeautyParams":
        """Return a new BeautyParams with non-None overrides applied and clamped."""
        data = asdict(self)
        valid_names = {f.name for f in fields(self)}
        for k, v in overrides.items():
            if v is not None and k in valid_names:
                data[k] = v
        return BeautyParams(**data).clamp()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self.clamp())

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BeautyParams":
        # Accept either a direct params dict or an analyze report JSON containing {"params": {...}}
        if "params" in data and isinstance(data["params"], dict):
            data = data["params"]
        base_preset = data.get("preset", "natural")
        base = get_preset(base_preset) if base_preset in PRESETS else cls()
        return base.with_overrides(data)

    @classmethod
    def from_json_file(cls, path: str | Path) -> "BeautyParams":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(raw)


PRESETS: Dict[str, BeautyParams] = {
    "natural": BeautyParams(
        preset="natural",
        smooth=0.35,
        blemish=0.30,
        deshine=0.40,
        whiten=0.15,
        tone=0.20,
        slim=0.12,
        eye=0.10,
        exposure=0.05,
        warmth=0.02,
        contrast=0.05,
        saturation=0.04,
    ),
    "warm": BeautyParams(
        preset="warm",
        smooth=0.38,
        blemish=0.32,
        deshine=0.38,
        whiten=0.12,
        tone=0.22,
        slim=0.12,
        eye=0.10,
        exposure=0.06,
        warmth=0.18,
        contrast=-0.04,
        saturation=0.06,
    ),
    "cool": BeautyParams(
        preset="cool",
        smooth=0.40,
        blemish=0.35,
        deshine=0.45,
        whiten=0.25,
        tone=0.25,
        slim=0.15,
        eye=0.12,
        exposure=0.08,
        warmth=-0.14,
        contrast=0.08,
        saturation=-0.04,
    ),
    "bright": BeautyParams(
        preset="bright",
        smooth=0.42,
        blemish=0.35,
        deshine=0.40,
        whiten=0.22,
        tone=0.25,
        slim=0.12,
        eye=0.10,
        exposure=0.24,
        warmth=-0.06,
        contrast=0.06,
        saturation=0.08,
    ),
}

PRESET_DESCRIPTIONS: Dict[str, str] = {
    "natural": "自然清透：轻磨皮 + 去油光 + 微提亮 + 自然肤色（日常口播默认首选）",
    "warm": "暖调知识博主：柔和暖光 + 细腻质感 + 低对比度电影感",
    "cool": "极简冷白：清透冷白皮 + 干净高光 + 利落对比度",
    "bright": "暗光提气色：专为室内灯光偏暗、偏黄原片设计",
}


def get_preset(name: str) -> BeautyParams:
    key = name.strip().lower()
    if key not in PRESETS:
        raise ValueError(f"Unknown preset '{name}'. Available: {', '.join(PRESETS.keys())}")
    return PRESETS[key].clamp()
