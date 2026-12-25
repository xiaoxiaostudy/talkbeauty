"""End-to-end video processing pipeline piping processed BGR frames into ffmpeg H.264 + AAC mux."""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import cv2

from .analyzer import analyze_video
from .beauty import apply_face_beauty
from .color import apply_color_grade
from .config import BeautyParams, get_preset
from .landmarks import FaceTracker


def process_video(
    input_path: str | Path,
    output_path: str | Path,
    params: Optional[BeautyParams] = None,
    auto: bool = False,
    overrides: Optional[Dict[str, Any]] = None,
    crf: int = 18,
    ffmpeg_preset: str = "fast",
    model_path: Optional[str | Path] = None,
    quiet: bool = False,
) -> Dict[str, Any]:
    """Process a talking-head video with beauty + color grading and lossless audio copy via ffmpeg."""
    in_path = Path(input_path)
    out_path = Path(output_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"Input video not found: {in_path}")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg not found in PATH. Please install ffmpeg.")

    analysis_report: Optional[Dict[str, Any]] = None
    if auto:
        analysis_report = analyze_video(
            in_path,
            overrides=overrides,
            model_path=model_path,
        )
        effective_params = BeautyParams.from_dict(analysis_report["params"])
    else:
        base = params if params is not None else get_preset("natural")
        effective_params = base.with_overrides(overrides or {})

    cap = cv2.VideoCapture(str(in_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {in_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Ensure even dimensions for yuv420p H.264 compatibility
    vf_args = []
    if width % 2 != 0 or height % 2 != 0:
        vf_args = ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{width}x{height}",
        "-r", f"{fps:.6f}",
        "-i", "pipe:0",
        "-i", str(in_path),
        "-map", "0:v:0",
        "-map", "1:a?",
        *vf_args,
        "-c:v", "libx264",
        "-preset", ffmpeg_preset,
        "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(out_path),
    ]

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    t0 = time.perf_counter()
    processed_frames = 0
    detected_frames = 0

    try:
        with FaceTracker(model_path=model_path, smooth_temporal=True) as tracker:
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                pts = tracker.detect(frame)
                if pts is not None:
                    detected_frames += 1
                    frame = apply_face_beauty(frame, pts, effective_params)
                frame = apply_color_grade(frame, effective_params)

                assert proc.stdin is not None
                proc.stdin.write(frame.tobytes())
                processed_frames += 1

                if not quiet and total_frames > 0 and (processed_frames % max(1, int(fps * 2)) == 0 or processed_frames == total_frames):
                    pct = 100.0 * processed_frames / total_frames
                    elapsed = time.perf_counter() - t0
                    cur_fps = processed_frames / max(1e-3, elapsed)
                    print(
                        f"\r[talkbeauty] {processed_frames}/{total_frames} ({pct:5.1f}%) | {cur_fps:.1f} fps",
                        end="",
                        file=sys.stderr,
                        flush=True,
                    )
    finally:
        cap.release()
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except Exception:
                pass

    stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
    ret = proc.wait()
    if not quiet:
        print("", file=sys.stderr)

    if ret != 0:
        err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg failed (exit {ret}): {err_msg}")

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "input": str(in_path),
        "output": str(out_path),
        "frames_processed": processed_frames,
        "frames_with_face": detected_frames,
        "elapsed_sec": elapsed,
        "avg_fps": round(processed_frames / max(1e-3, elapsed), 2),
        "params": effective_params.to_dict(),
        "analysis": analysis_report,
    }
