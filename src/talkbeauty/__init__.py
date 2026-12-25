"""talkbeauty: Lightweight talking-head beauty & filter kit for AI Agent pipelines."""

from .config import BeautyParams, PRESETS, get_preset
from .analyzer import analyze_video
from .pipeline import process_video
from . import profiles

__all__ = [
    "BeautyParams",
    "PRESETS",
    "get_preset",
    "analyze_video",
    "process_video",
    "profiles",
]
__version__ = "0.3.0"
