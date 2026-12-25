"""Command-line interface for talkbeauty."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .analyzer import analyze_video
from .config import BeautyParams, PRESETS, PRESET_DESCRIPTIONS, get_preset
from .pipeline import process_video
from . import profiles as profile_store

PARAM_KEYS = [
    "smooth", "blemish", "deshine", "whiten", "tone",
    "slim", "eye", "exposure", "warmth", "contrast", "saturation",
    "exclude_glasses",
]

NO_PROFILE_HINT = (
    "尚未保存专属美颜配置 / No saved beauty profile found.\n"
    "请先运行 / First run:  talkbeauty tune <your_video.mp4>\n"
    "在网页里拖动滑块调好效果，点击「保存为我的专属美颜配置」，之后即可用 talkbeauty apply 一键套用。\n"
    "（也可以用 talkbeauty profile save default --preset natural 直接保存一个预设。）"
)


def _add_param_args(parser: argparse.ArgumentParser) -> None:
    g = parser.add_argument_group("Beauty & Filter Parameters (optional overrides)")
    g.add_argument("--smooth", type=float, default=None, help="Skin smoothing 0.0..1.0 (frequency-separated)")
    g.add_argument("--blemish", type=float, default=None, help="Blemish/acne spot suppression 0.0..1.0")
    g.add_argument("--deshine", type=float, default=None, help="Specular oil highlight removal 0.0..1.0")
    g.add_argument("--whiten", type=float, default=None, help="Subtle skin brightening 0.0..1.0")
    g.add_argument("--tone", type=float, default=None, help="Skin tone evening 0.0..1.0")
    g.add_argument("--slim", type=float, default=None, help="Subtle jawline/cheek slimming 0.0..1.0")
    g.add_argument("--eye", type=float, default=None, help="Subtle eye enlargement 0.0..1.0")
    g.add_argument("--exposure", type=float, default=None, help="Global exposure -1.0..1.0")
    g.add_argument("--warmth", type=float, default=None, help="Color temperature -1.0 (cool) .. +1.0 (warm)")
    g.add_argument("--contrast", type=float, default=None, help="Global contrast -1.0..1.0")
    g.add_argument("--saturation", type=float, default=None, help="Global vibrance/saturation -1.0..1.0")
    g.add_argument(
        "--exclude-glasses",
        action="store_true",
        default=None,
        help="Add extra exclusion margin around glasses frames & nose bridge",
    )


def _collect_overrides(args: argparse.Namespace) -> Dict[str, Any]:
    return {k: getattr(args, k, None) for k in PARAM_KEYS if getattr(args, k, None) is not None}


def _print(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="talkbeauty",
        description="Lightweight talking-head video beauty & filter CLI with AI auto-tuning, a web tuning UI and saved user profiles.",
    )
    parser.add_argument("--version", action="version", version="talkbeauty 0.3.0")
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. analyze
    p_an = sub.add_parser(
        "analyze",
        help="Sample face frames, compute skin/lighting metrics, recommend tuned params & render preview.jpg",
    )
    p_an.add_argument("input", help="Input video path")
    p_an.add_argument("--samples", type=int, default=5, help="Number of frames to sample (default: 5)")
    p_an.add_argument("--out-json", dest="out_json", default=None, help="Save JSON analysis report to path")
    p_an.add_argument("--preview", default=None, help="Save Before/After comparison image (e.g. preview.jpg)")
    p_an.add_argument("--model", default=None, help="Optional path to face_landmarker.task")
    p_an.add_argument("--lang", choices=["zh", "en"], default="zh", help="Language of diagnosis text: zh (default) or en")
    _add_param_args(p_an)

    # 2. process
    p_pr = sub.add_parser(
        "process",
        help="Apply beauty & filter grading to a talking-head video and mux original audio",
    )
    p_pr.add_argument("input", help="Input video path")
    p_pr.add_argument("output", help="Output MP4 path")
    p_pr.add_argument("--auto", action="store_true", help="Auto-analyze input video and tune parameters")
    p_pr.add_argument(
        "--preset",
        choices=list(PRESETS.keys()),
        default=None,
        help="Base talking-head preset (natural, warm, cool, bright)",
    )
    p_pr.add_argument(
        "--params",
        dest="params_json",
        default=None,
        help="Load parameters from a JSON file (e.g. report.json from analyze)",
    )
    p_pr.add_argument(
        "--profile",
        nargs="?",
        const="__default__",
        default=None,
        help="Load parameters from a saved profile (default profile if no name given)",
    )
    p_pr.add_argument("--crf", type=int, default=18, help="H.264 CRF quality (lower=better, default: 18)")
    p_pr.add_argument("--ffmpeg-preset", default="fast", help="x264 speed preset (default: fast)")
    p_pr.add_argument("--model", default=None, help="Optional path to face_landmarker.task")
    p_pr.add_argument("--quiet", action="store_true", help="Suppress progress output")
    _add_param_args(p_pr)

    # 3. presets
    sub.add_parser("presets", help="List available talking-head presets and their default parameters")

    # 4. tune (web UI)
    p_tu = sub.add_parser("tune", help="Open the interactive local web tuning page (Before/After split slider)")
    p_tu.add_argument("media", nargs="?", default=None, help="Optional talking-head video or image to load")
    p_tu.add_argument("--port", type=int, default=8765, help="Port for the local server (default: 8765)")
    p_tu.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1, local only)")
    p_tu.add_argument("--no-browser", action="store_true", help="Do not open the browser automatically")
    p_tu.add_argument("--model", default=None, help="Optional path to face_landmarker.task")
    p_tu.add_argument(
        "--lang",
        choices=["auto", "en", "zh"],
        default="auto",
        help="Initial UI language: auto (browser language / saved choice, default), en, or zh",
    )

    # 5. apply (one-click remembered profile)
    p_ap = sub.add_parser("apply", help="One-click apply your saved beauty profile to a video")
    p_ap.add_argument("input", help="Input video path")
    p_ap.add_argument("output", help="Output MP4 path")
    p_ap.add_argument("--profile", default=None, help="Saved profile name (default: the active default profile)")
    p_ap.add_argument(
        "--fallback",
        choices=["hint", "auto", "natural"],
        default="hint",
        help="What to do if no profile is saved: hint (exit with instructions, default), auto (AI auto-tune), natural (natural preset)",
    )
    p_ap.add_argument("--crf", type=int, default=18, help="H.264 CRF quality (lower=better, default: 18)")
    p_ap.add_argument("--ffmpeg-preset", default="fast", help="x264 speed preset (default: fast)")
    p_ap.add_argument("--model", default=None, help="Optional path to face_landmarker.task")
    p_ap.add_argument("--quiet", action="store_true", help="Suppress progress output")
    _add_param_args(p_ap)

    # 6. profile
    p_pf = sub.add_parser("profile", help="Manage saved beauty profiles in ~/.talkbeauty/")
    pf_sub = p_pf.add_subparsers(dest="profile_command", required=True)

    pf_sub.add_parser("list", help="List saved profiles and show which is default")

    pf_show = pf_sub.add_parser("show", help="Print JSON parameters of a saved profile")
    pf_show.add_argument("name", nargs="?", default=None, help="Profile name (default: active default profile)")

    pf_save = pf_sub.add_parser("save", help="Save/update a profile from flags, a preset, or a JSON file")
    pf_save.add_argument("name", nargs="?", default="default", help="Profile name (default: default)")
    pf_save.add_argument("--from-json", dest="from_json", default=None, help="Load parameters from a JSON file (params or analyze report)")
    pf_save.add_argument("--preset", choices=list(PRESETS.keys()), default=None, help="Start from a preset")
    pf_save.add_argument("--from-profile", dest="from_profile", default=None, help="Start from another saved profile")
    pf_save.add_argument("--set-default", action="store_true", help="Also make this the default profile")
    pf_save.add_argument("--note", default=None, help="Optional note stored with the profile")
    _add_param_args(pf_save)

    pf_def = pf_sub.add_parser("set-default", help="Set the default profile used by 'talkbeauty apply'")
    pf_def.add_argument("name", help="Profile name")

    pf_del = pf_sub.add_parser("delete", help="Delete a saved profile")
    pf_del.add_argument("name", help="Profile name")

    pf_sub.add_parser("path", help="Print where profiles are stored")

    return parser


def _resolve_profile_name(name: Optional[str]) -> str:
    if name is None or name == "__default__":
        return profile_store.get_default_name()
    return name


def _cmd_profile(args: argparse.Namespace) -> int:
    cmd = args.profile_command
    try:
        if cmd == "list":
            _print(profile_store.summary())
            return 0
        if cmd == "path":
            _print({"home": str(profile_store.home_dir()), "profiles_dir": str(profile_store.profiles_dir()),
                    "config": str(profile_store.config_path()), "default_profile": profile_store.get_default_name()})
            return 0
        if cmd == "show":
            name = _resolve_profile_name(args.name)
            doc = profile_store.load_profile(name)
            doc = dict(doc)
            doc["path"] = str(profile_store.profile_path(name))
            doc["is_default"] = name == profile_store.get_default_name()
            _print(doc)
            return 0
        if cmd == "save":
            name = args.name or "default"
            overrides = _collect_overrides(args)
            if args.from_json:
                base = BeautyParams.from_json_file(args.from_json)
            elif args.from_profile:
                base = profile_store.load_profile_params(args.from_profile)
            elif args.preset:
                base = get_preset(args.preset)
            elif profile_store.has_profile(name):
                base = profile_store.load_profile_params(name)
            else:
                base = get_preset("natural")
            params = base.with_overrides(overrides)
            doc = profile_store.save_profile(name, params, source="cli", note=args.note, make_default=args.set_default)
            out = dict(doc)
            out["path"] = str(profile_store.profile_path(name))
            out["default_profile"] = profile_store.get_default_name()
            out["next"] = "talkbeauty apply input.mp4 output.mp4" + ("" if name == profile_store.get_default_name() else f" --profile {name}")
            _print(out)
            return 0
        if cmd == "set-default":
            name = profile_store.set_default(args.name)
            _print({"ok": True, "default_profile": name, "config": str(profile_store.config_path())})
            return 0
        if cmd == "delete":
            profile_store.delete_profile(args.name)
            _print({"ok": True, "deleted": args.name})
            return 0
    except profile_store.ProfileNotFound as e:
        print(f"[talkbeauty] 找不到配置 / profile not found: {e}", file=sys.stderr)
        print(NO_PROFILE_HINT, file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"[talkbeauty] {e}", file=sys.stderr)
        return 2
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "presets":
        out = {
            name: {
                "description": PRESET_DESCRIPTIONS[name],
                "params": p.to_dict(),
            }
            for name, p in PRESETS.items()
        }
        _print(out)
        return 0

    if args.command == "profile":
        return _cmd_profile(args)

    if args.command == "tune":
        from .tune_server import run_tune_server
        if args.media and not Path(args.media).expanduser().is_file():
            print(f"[talkbeauty] 文件不存在 / file not found: {args.media}", file=sys.stderr)
            return 2
        return run_tune_server(
            media=args.media,
            port=args.port,
            host=args.host,
            open_browser=not args.no_browser,
            model_path=args.model,
            lang=args.lang,
        )

    if args.command == "analyze":
        overrides = _collect_overrides(args)
        report = analyze_video(
            input_path=args.input,
            num_samples=args.samples,
            out_json=args.out_json,
            preview_path=args.preview,
            overrides=overrides,
            model_path=args.model,
            lang=args.lang,
        )
        _print(report)
        return 0

    if args.command == "apply":
        overrides = _collect_overrides(args)
        name = _resolve_profile_name(args.profile)
        base_params: Optional[BeautyParams] = None
        auto = False
        used: Dict[str, Any]
        if profile_store.has_profile(name):
            base_params = profile_store.load_profile_params(name)
            used = {"profile": name, "path": str(profile_store.profile_path(name))}
        else:
            if args.fallback == "hint":
                print(f"[talkbeauty] 配置 '{name}' 不存在 ({profile_store.profile_path(name) if _safe_name(name) else name})", file=sys.stderr)
                print(NO_PROFILE_HINT, file=sys.stderr)
                return 2
            if args.fallback == "auto":
                auto = True
                used = {"profile": None, "fallback": "auto"}
            else:
                base_params = get_preset("natural")
                used = {"profile": None, "fallback": "natural"}
            print(f"[talkbeauty] 未找到配置 '{name}'，已回退到 {args.fallback}。建议先运行 talkbeauty tune 保存专属配置。", file=sys.stderr)

        result = process_video(
            input_path=args.input,
            output_path=args.output,
            params=base_params,
            auto=auto,
            overrides=overrides,
            crf=args.crf,
            ffmpeg_preset=args.ffmpeg_preset,
            model_path=args.model,
            quiet=args.quiet,
        )
        result = {"applied": used, **result}
        _print(result)
        return 0

    if args.command == "process":
        overrides = _collect_overrides(args)
        base_params: Optional[BeautyParams] = None
        profile_used: Optional[str] = None
        if args.params_json:
            base_params = BeautyParams.from_json_file(args.params_json)
        elif args.profile is not None:
            profile_used = _resolve_profile_name(args.profile)
            try:
                base_params = profile_store.load_profile_params(profile_used)
            except profile_store.ProfileNotFound:
                print(f"[talkbeauty] 找不到配置 / profile not found: {profile_used}", file=sys.stderr)
                print(NO_PROFILE_HINT, file=sys.stderr)
                return 2
        elif args.preset:
            base_params = get_preset(args.preset)

        result = process_video(
            input_path=args.input,
            output_path=args.output,
            params=base_params,
            auto=bool(args.auto and not args.params_json and profile_used is None),
            overrides=overrides,
            crf=args.crf,
            ffmpeg_preset=args.ffmpeg_preset,
            model_path=args.model,
            quiet=args.quiet,
        )
        if profile_used:
            result = {"profile": profile_used, **result}
        _print(result)
        return 0

    parser.print_help()
    return 1


def _safe_name(name: str) -> bool:
    try:
        profile_store.validate_name(name)
        return True
    except ValueError:
        return False


if __name__ == "__main__":
    raise SystemExit(main())
