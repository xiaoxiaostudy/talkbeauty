"""Interactive local web tuning UI: `talkbeauty tune [video_or_image]`.

Pure Python standard-library HTTP server (ThreadingHTTPServer). Serves a single-page
dark studio UI with a draggable Before/After split slider, preset chips, AI auto-tune,
7 live sliders and one-click profile saving to ~/.talkbeauty/profiles/.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
import urllib.parse
import webbrowser

import cv2
import numpy as np

from . import profiles as profile_store
from .analyzer import _measure_frame, _recommend_params, analyze_video, normalize_lang, preset_description
from .beauty import apply_face_beauty
from .color import apply_color_grade
from .config import BeautyParams, PRESETS, PRESET_DESCRIPTIONS, get_preset
from .landmarks import FaceTracker

WEB_DIR = Path(__file__).resolve().parent / "web"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".mts", ".m2ts", ".3gp"}
MAX_UPLOAD_BYTES = 600 * 1024 * 1024
PREVIEW_MAX_SIDE = 1280

FRAME_LABELS_ZH = ["开头", "前段", "中间", "后段", "结尾"]


class TuneSession:
    """Holds the currently loaded media, extracted frames, and cached landmarks."""

    def __init__(self, model_path: Optional[str] = None) -> None:
        self.model_path = model_path
        self.lock = threading.RLock()
        self._tracker: Optional[FaceTracker] = None
        self.frames: List[Dict[str, Any]] = []
        self.source_path: Optional[Path] = None
        self.source_name: Optional[str] = None
        self.source_kind: Optional[str] = None
        self.media_info: Dict[str, Any] = {}
        self.analysis_cache: Optional[Dict[str, Any]] = None
        self.analysis_cache_key: Optional[Tuple[int, str]] = None
        self.lang: str = "auto"
        self.upload_dir = Path(tempfile.mkdtemp(prefix="talkbeauty_tune_"))
        self.version = 0

    # ------------------------------------------------------------------ tracker
    def tracker(self) -> FaceTracker:
        if self._tracker is None:
            self._tracker = FaceTracker(model_path=self.model_path, smooth_temporal=False)
        return self._tracker

    def close(self) -> None:
        if self._tracker is not None:
            try:
                self._tracker.close()
            except Exception:
                pass
            self._tracker = None

    # ------------------------------------------------------------------ loading
    @staticmethod
    def _fit(frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        m = max(h, w)
        if m > PREVIEW_MAX_SIDE:
            s = PREVIEW_MAX_SIDE / float(m)
            frame = cv2.resize(frame, (int(round(w * s)), int(round(h * s))), interpolation=cv2.INTER_AREA)
        return frame

    def _make_frame(self, idx: int, bgr: np.ndarray, label: str, t: float) -> Dict[str, Any]:
        bgr = self._fit(bgr)
        pts = self.tracker().detect(bgr)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        return {
            "index": idx,
            "label": label,
            "time_sec": round(float(t), 2),
            "bgr": bgr,
            "pts": pts,
            "has_face": pts is not None,
            "before_jpeg": buf.tobytes() if ok else b"",
            "width": int(bgr.shape[1]),
            "height": int(bgr.shape[0]),
        }

    def load_path(self, path: str | Path, display_name: Optional[str] = None) -> Dict[str, Any]:
        p = Path(path).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        ext = p.suffix.lower()
        with self.lock:
            if ext in IMAGE_EXTS:
                img = cv2.imread(str(p), cv2.IMREAD_COLOR)
                if img is None:
                    raise RuntimeError(f"Could not decode image: {p}")
                frames = [self._make_frame(0, img, "图片", 0.0)]
                kind = "image"
                info = {"width": int(img.shape[1]), "height": int(img.shape[0])}
            else:
                frames, info = self._extract_video_frames(p)
                kind = "video"
            if not frames:
                raise RuntimeError(f"No frames could be read from: {p}")
            self.frames = frames
            self.source_path = p
            self.source_name = display_name or p.name
            self.source_kind = kind
            self.media_info = info
            self.analysis_cache = None
            self.version += 1
        return self.state()

    def _extract_video_frames(self, p: Path, count: int = 5) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video: {p}")
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            duration = total / fps if total > 0 and fps > 0 else 0.0
            frames: List[Dict[str, Any]] = []
            if total > 1:
                positions = np.linspace(0.08, 0.92, count) if total > count else np.linspace(0, 1, max(1, total))
                for i, pos in enumerate(positions):
                    target = int(round(pos * (total - 1)))
                    cap.set(cv2.CAP_PROP_POS_FRAMES, target)
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        continue
                    label = FRAME_LABELS_ZH[i] if len(positions) == 5 else f"帧 {i + 1}"
                    frames.append(self._make_frame(len(frames), fr, label, target / fps))
            else:
                # Unknown frame count: read sequentially and keep up to ~600 frames spread
                collected: List[np.ndarray] = []
                while len(collected) < 3000:
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    collected.append(fr)
                if collected:
                    idxs = np.linspace(0, len(collected) - 1, min(count, len(collected))).astype(int)
                    for i, k in enumerate(idxs):
                        frames.append(self._make_frame(len(frames), collected[int(k)], FRAME_LABELS_ZH[i] if len(idxs) == 5 else f"帧 {i + 1}", int(k) / fps))
            # Prefer frames with a detected face; keep order
            with_face = [f for f in frames if f["has_face"]]
            if with_face:
                frames = with_face
            for i, f in enumerate(frames):
                f["index"] = i
            info = {
                "width": width,
                "height": height,
                "fps": round(float(fps), 3),
                "total_frames": total,
                "duration_sec": round(duration, 2),
            }
            return frames, info
        finally:
            cap.release()

    def load_upload(self, filename: str, data: bytes) -> Dict[str, Any]:
        safe = Path(filename or "upload.bin").name
        ext = Path(safe).suffix.lower()
        if ext not in IMAGE_EXTS and ext not in VIDEO_EXTS:
            # sniff image
            arr = np.frombuffer(data, dtype=np.uint8)
            if cv2.imdecode(arr, cv2.IMREAD_COLOR) is not None:
                safe += ".jpg"
            else:
                raise ValueError(f"Unsupported file type: {ext or '(none)'}")
        dest = self.upload_dir / f"{int(time.time() * 1000)}_{safe}"
        dest.write_bytes(data)
        return self.load_path(dest, display_name=safe)

    # ------------------------------------------------------------------ state
    def state(self) -> Dict[str, Any]:
        default_name = profile_store.get_default_name()
        saved = None
        if profile_store.has_profile(default_name):
            try:
                saved = profile_store.load_profile(default_name)
            except Exception:
                saved = None
        return {
            "version": self.version,
            "source": {
                "name": self.source_name,
                "kind": self.source_kind,
                "info": self.media_info,
            },
            "frames": [
                {
                    "index": f["index"],
                    "label": f["label"],
                    "time_sec": f["time_sec"],
                    "has_face": f["has_face"],
                    "width": f["width"],
                    "height": f["height"],
                }
                for f in self.frames
            ],
            "presets": {
                name: {
                    "description": PRESET_DESCRIPTIONS[name],
                    "description_en": preset_description(name, "en"),
                    "params": p.to_dict(),
                }
                for name, p in PRESETS.items()
            },
            "lang": self.lang,
            "default_params": get_preset("natural").to_dict(),
            "profiles": profile_store.summary(),
            "saved_default_profile": saved,
            "profile_dir": str(profile_store.profiles_dir()),
        }

    def get_frame(self, idx: int) -> Dict[str, Any]:
        if not self.frames:
            raise LookupError("No media loaded. Upload a video or image first.")
        if idx < 0 or idx >= len(self.frames):
            raise IndexError(f"frame index {idx} out of range (0..{len(self.frames) - 1})")
        return self.frames[idx]

    # ------------------------------------------------------------------ render
    def render(self, idx: int, params: BeautyParams) -> np.ndarray:
        with self.lock:
            f = self.get_frame(idx)
            out = f["bgr"]
            if f["pts"] is not None:
                out = apply_face_beauty(out, f["pts"], params)
            out = apply_color_grade(out, params)
            return out

    def render_jpeg(self, idx: int, params: BeautyParams, quality: int = 90) -> bytes:
        out = self.render(idx, params)
        ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        return buf.tobytes()

    # ------------------------------------------------------------------ analyze
    def analyze(self, idx: Optional[int] = None, lang: str = "zh") -> Dict[str, Any]:
        lang = normalize_lang(lang)
        with self.lock:
            if not self.frames:
                raise LookupError("No media loaded. Upload a video or image first.")
            cache_key = (self.version, lang)
            if idx is None and self.analysis_cache is not None and self.analysis_cache_key == cache_key:
                return self.analysis_cache

            report: Optional[Dict[str, Any]] = None
            if idx is None and self.source_kind == "video" and self.source_path is not None:
                try:
                    report = analyze_video(self.source_path, num_samples=5, model_path=self.model_path, lang=lang)
                    if report.get("faces_sampled", 0) == 0:
                        report = None
                except Exception:
                    report = None

            if report is None:
                targets = [self.get_frame(idx)] if idx is not None else list(self.frames)
                metrics = []
                for f in targets:
                    if f["pts"] is None:
                        continue
                    m = _measure_frame(f["bgr"], f["pts"], f["index"], f["time_sec"])
                    if m is not None:
                        metrics.append(m)
                if not metrics:
                    base = get_preset("natural")
                    report = {
                        "faces_sampled": 0,
                        "metrics": {},
                        "recommended_preset": "natural",
                        "preset_description": preset_description("natural", lang),
                        "params": base.to_dict(),
                        "diagnosis": [
                            "No face was detected in the selected frame(s); showing the default natural settings, which you can fine-tune manually."
                            if lang == "en"
                            else "未在所选画面中检测到人脸，已给出 natural 自然清透默认参数，可手动微调。"
                        ],
                    }
                else:
                    avg = {
                        "face_luma": round(float(np.mean([m.face_luma for m in metrics])), 2),
                        "color_temp_bias": round(float(np.mean([m.color_temp_bias for m in metrics])), 4),
                        "shine_ratio": round(float(np.mean([m.shine_ratio for m in metrics])), 4),
                        "blemish_score": round(float(np.mean([m.blemish_score for m in metrics])), 4),
                        "contrast_score": round(float(np.mean([m.contrast_score for m in metrics])), 4),
                        "face_width_ratio": round(float(np.mean([m.face_width_ratio for m in metrics])), 4),
                    }
                    preset_name, params, diagnosis = _recommend_params(avg, lang=lang)
                    report = {
                        "faces_sampled": len(metrics),
                        "metrics": avg,
                        "recommended_preset": preset_name,
                        "preset_description": preset_description(preset_name, lang),
                        "params": params.to_dict(),
                        "diagnosis": diagnosis,
                    }
            report = dict(report)
            report["lang"] = lang
            report["scope"] = "frame" if idx is not None else "media"
            if idx is None:
                self.analysis_cache = report
                self.analysis_cache_key = cache_key
            return report


SESSION: Optional[TuneSession] = None


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


class TuneHandler(BaseHTTPRequestHandler):
    server_version = "talkbeauty-tune/0.2"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter logs
        if os.environ.get("TALKBEAUTY_TUNE_VERBOSE"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------- helpers
    def _send(self, status: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, obj: Any) -> None:
        self._send(status, _json_bytes(obj), "application/json; charset=utf-8")

    def _error(self, status: int, msg: str) -> None:
        self._json(status, {"ok": False, "error": msg})

    def _read_body(self, limit: int = MAX_UPLOAD_BYTES) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ValueError("Request body too large")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json(self) -> Dict[str, Any]:
        raw = self._read_body(limit=4 * 1024 * 1024)
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    @property
    def session(self) -> TuneSession:
        assert SESSION is not None
        return SESSION

    # ------------------------------------------------------------- GET
    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
                qlang = (qs.get("lang") or [None])[0]
                lang = qlang if qlang in ("en", "zh", "auto") else self.session.lang
                html = html.replace("__TALKBEAUTY_LANG__", lang or "auto")
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                target = (WEB_DIR / rel).resolve()
                if WEB_DIR.resolve() not in target.parents or not target.is_file():
                    return self._error(404, "not found")
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                return self._send(200, target.read_bytes(), ctype)
            if path == "/api/state":
                with self.session.lock:
                    return self._json(200, {"ok": True, **self.session.state()})
            if path == "/api/frame":
                idx = int((qs.get("index") or ["0"])[0])
                with self.session.lock:
                    f = self.session.get_frame(idx)
                    return self._send(200, f["before_jpeg"], "image/jpeg")
            if path == "/api/presets":
                return self._json(200, {"ok": True, "presets": self.session.state()["presets"]})
            if path == "/api/profiles":
                return self._json(200, {"ok": True, **profile_store.summary()})
            if path == "/api/profile":
                name = (qs.get("name") or [None])[0]
                doc = profile_store.load_profile(name)
                return self._json(200, {"ok": True, "profile": doc})
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            if path == "/healthz":
                return self._json(200, {"ok": True})
            return self._error(404, f"not found: {path}")
        except (LookupError, IndexError) as e:
            return self._error(404, str(e))
        except profile_store.ProfileNotFound as e:
            return self._error(404, f"profile not found: {e}")
        except Exception as e:  # pragma: no cover
            return self._error(500, f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/api/preview":
                data = self._read_json()
                idx = int(data.get("frame", data.get("frame_index", 0)) or 0)
                params = BeautyParams.from_dict(data.get("params") or {})
                t0 = time.perf_counter()
                jpeg = self.session.render_jpeg(idx, params)
                ms = (time.perf_counter() - t0) * 1000.0
                if (qs.get("format") or [""])[0] == "json":
                    return self._json(200, {
                        "ok": True,
                        "frame": idx,
                        "params": params.to_dict(),
                        "render_ms": round(ms, 1),
                        "jpeg_base64": base64.b64encode(jpeg).decode("ascii"),
                    })
                return self._send(200, jpeg, "image/jpeg", {"X-Render-Ms": f"{ms:.1f}"})

            if path == "/api/analyze":
                data = self._read_json()
                idx = data.get("frame", data.get("frame_index"))
                idx = int(idx) if idx is not None and data.get("scope") == "frame" else None
                lang = data.get("lang") or (qs.get("lang") or ["zh"])[0]
                report = self.session.analyze(idx, lang=str(lang))
                return self._json(200, {"ok": True, **report})

            if path == "/api/profile/save":
                data = self._read_json()
                name = str(data.get("name") or "default")
                params_in = data.get("params") or {}
                if not isinstance(params_in, dict):
                    return self._error(400, "params must be an object")
                params = BeautyParams.from_dict(params_in)
                make_default = bool(data.get("set_default", name == "default"))
                doc = profile_store.save_profile(name, params, source="tune-ui", make_default=make_default)
                saved_name = doc["name"]
                cmd = "talkbeauty apply input.mp4 output.mp4"
                if saved_name != profile_store.get_default_name():
                    cmd += f" --profile {saved_name}"
                return self._json(200, {
                    "ok": True,
                    "profile": doc,
                    "path": str(profile_store.profile_path(saved_name)),
                    "command": cmd,
                    "message": "已保存！以后让 AI 直接运行 talkbeauty apply 即可一键套用你的专属美颜参数",
                    "message_en": "Saved! From now on, just have your AI run talkbeauty apply to use your personal beauty settings.",
                    "profiles": profile_store.summary(),
                })

            if path == "/api/profile/set-default":
                data = self._read_json()
                name = profile_store.set_default(str(data.get("name") or "default"))
                return self._json(200, {"ok": True, "default_profile": name})

            if path == "/api/upload":
                filename = (qs.get("filename") or ["upload"])[0]
                filename = urllib.parse.unquote(filename)
                data = self._read_body()
                if not data:
                    return self._error(400, "empty upload")
                st = self.session.load_upload(filename, data)
                return self._json(200, {"ok": True, **st})

            if path == "/api/load":
                data = self._read_json()
                p = data.get("path")
                if not p:
                    return self._error(400, "missing path")
                st = self.session.load_path(str(p))
                return self._json(200, {"ok": True, **st})

            return self._error(404, f"not found: {path}")
        except (LookupError, IndexError) as e:
            return self._error(404, str(e))
        except profile_store.ProfileNotFound as e:
            return self._error(404, f"profile not found: {e}")
        except (ValueError, FileNotFoundError, RuntimeError, json.JSONDecodeError) as e:
            return self._error(400, f"{type(e).__name__}: {e}")
        except Exception as e:  # pragma: no cover
            return self._error(500, f"{type(e).__name__}: {e}")


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def run_tune_server(
    media: Optional[str] = None,
    port: int = 8765,
    host: str = "127.0.0.1",
    open_browser: bool = True,
    model_path: Optional[str] = None,
    lang: str = "auto",
) -> int:
    global SESSION
    SESSION = TuneSession(model_path=model_path)
    SESSION.lang = lang if lang in ("auto", "en", "zh") else "auto"
    if media:
        print(f"[talkbeauty] 正在提取代表帧 / extracting frames from {media} ...", file=sys.stderr)
        SESSION.load_path(media)
        n_face = sum(1 for f in SESSION.frames if f["has_face"])
        print(f"[talkbeauty] 已载入 {len(SESSION.frames)} 帧（检测到人脸 {n_face} 帧）", file=sys.stderr)

    chosen = port
    for candidate in range(port, port + 20):
        if _port_free(host, candidate):
            chosen = candidate
            break
    if chosen != port:
        print(f"[talkbeauty] 端口 {port} 已被占用，改用 {chosen}", file=sys.stderr)

    httpd = ThreadingHTTPServer((host, chosen), TuneHandler)
    httpd.daemon_threads = True
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{chosen}/"
    print(f"[talkbeauty] 调参页面已启动 / tuning UI: {url}", flush=True)
    print("[talkbeauty] 按 Ctrl+C 结束 / press Ctrl+C to stop", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[talkbeauty] 调参页面已关闭 / tuning UI stopped", file=sys.stderr)
    finally:
        httpd.server_close()
        SESSION.close()
    return 0
