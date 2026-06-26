"""主应用:CLI 解析 + 主渲染循环 + 音频协调."""
from __future__ import annotations

import argparse
import sys
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from salary_cat.audio_player import AudioPlayer
from salary_cat.gif_loader import (
    GifFrame,
    crop_frames_to_content,
    fit_size,
    load_gif,
    prepare_frames,
    resolve_gif_path,
)
from salary_cat.lyrics import LyricLine, find_current_line, parse_lrc
from salary_cat.playback_clock import PlaybackClock
from salary_cat.renderer import TerminalRenderer

LOVE_MESSAGE = "我真的特别爱你 月薪喵"
BACKGROUND: tuple[int, int, int] | None = None
VERTICAL_MARGIN_ROWS = 1
DEFAULT_SCALE = 1.0
DEFAULT_MUSIC = "music.mp3"
DEFAULT_GIF = "salary_cat.gif"


@dataclass(frozen=True)
class RenderedFrame:
    lines: list[str]
    duration: float


# 歌词偏移量合法范围:±10 分钟(超过此值几乎肯定是误用)
_LYRICS_OFFSET_MIN_MS = -600_000
_LYRICS_OFFSET_MAX_MS = 600_000


def _parse_lyrics_offset(value: str) -> int:
    """argparse type 校验:--lyrics-offset 必须是 ±10 分钟内的整数."""
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"--lyrics-offset must be an integer, got {value!r}"
        )
    if not _LYRICS_OFFSET_MIN_MS <= n <= _LYRICS_OFFSET_MAX_MS:
        raise argparse.ArgumentTypeError(
            f"--lyrics-offset must be in "
            f"[{_LYRICS_OFFSET_MIN_MS}, {_LYRICS_OFFSET_MAX_MS}] ms, got {n}"
        )
    return n


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """解析命令行参数."""
    parser = argparse.ArgumentParser(
        prog="salary-cat",
        description="Render 月薪喵 GIF as smooth ANSI TrueColor terminal animation.",
    )
    parser.add_argument(
        "--gif",
        default=DEFAULT_GIF,
        help=f"GIF path. Defaults to ./{DEFAULT_GIF} (case-insensitive).",
    )
    parser.add_argument(
        "--fps", action="store_true", help="Show live FPS on the bottom line."
    )
    parser.add_argument(
        "--dither",
        action="store_true",
        help="Enable Floyd-Steinberg dithering after scaling.",
    )
    parser.add_argument(
        "--dither-levels",
        type=int,
        default=32,
        help="Color levels per channel for dithering, from 2 to 256. Default: 32.",
    )
    parser.add_argument(
        "--margin-rows",
        type=int,
        default=VERTICAL_MARGIN_ROWS,
        help="Blank terminal rows above and below the animation. Default: 1.",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=DEFAULT_SCALE,
        help="Animation scale from 0.1 to 1.0. Default: 1.0.",
    )
    parser.add_argument(
        "--no-trim",
        action="store_true",
        help="Keep transparent GIF padding instead of cropping it before scaling.",
    )
    parser.add_argument(
        "--alpha-threshold",
        type=int,
        default=200,
        help="Transparent pixel cutoff from 0 to 255. Default: 200.",
    )
    parser.add_argument(
        "--half-block",
        action="store_true",
        help="Use higher-resolution half-block rendering.",
    )
    parser.add_argument(
        "--smooth",
        action="store_true",
        help="Use antialiased scaling. Default is sharp nearest-neighbor.",
    )
    parser.add_argument(
        "--music",
        default=None,
        help=f"MP3 file to play. Default: {DEFAULT_MUSIC} for salary_cat.gif only.",
    )
    parser.add_argument("--no-music", action="store_true", help="Disable music playback.")
    parser.add_argument(
        "--lrc",
        default=None,
        help="LRC lyrics file. Defaults to <gif_stem>.lrc next to the GIF.",
    )
    parser.add_argument(
        "--no-lyrics",
        action="store_true",
        help="Disable lyrics display even if .lrc exists.",
    )
    parser.add_argument(
        "--lyrics-offset",
        type=_parse_lyrics_offset,
        default=0,
        help=(
            "Lyrics sync offset in milliseconds (±10 min max). "
            "Positive delays lyrics (look earlier in LRC); "
            "negative advances lyrics (look later in LRC). Default: 0."
        ),
    )
    parser.add_argument(
        "--message",
        default=None,
        help=f"Footer message. Default: '{LOVE_MESSAGE}' for salary_cat.gif only.",
    )
    parser.add_argument("--no-message", action="store_true", help="Hide the footer message.")
    return parser.parse_args(list(argv) if argv is not None else None)


def is_original_cat_gif(gif_path: Path) -> bool:
    """判断是否为默认的月薪喵 GIF,用于启用内置 footer 和音乐."""
    return gif_path.name.lower() in {"salary_cat.gif", "cat.gif"}


def prerender_for_terminal(
    frames: list[GifFrame],
    renderer: TerminalRenderer,
    terminal_size: tuple[int, int],
    dither: bool,
    dither_levels: int,
    margin_rows: int,
    alpha_threshold: int,
    smooth: bool,
    scale: float,
) -> tuple[list[RenderedFrame], int]:
    """把帧缩放并渲染为 ANSI 行,返回 (渲染结果列表, 图像宽度)."""
    reserved_rows = 1 + (max(0, margin_rows) * 2)
    target_size = fit_size(
        frames[0].image.size,
        terminal_size,
        reserved_rows=reserved_rows,
        scale_factor=scale,
    )
    prepared = prepare_frames(
        frames,
        target_size,
        background=renderer.background,
        dither=dither,
        dither_levels=dither_levels,
        alpha_threshold=alpha_threshold,
        smooth=smooth,
    )
    rendered = [
        RenderedFrame(renderer.render_image_lines(frame.image), frame.duration)
        for frame in prepared
    ]
    return rendered, target_size[0]


def sleep_until(target_time: float) -> None:
    """高精度 sleep:小步长切片避免长时间占用."""
    while True:
        remaining = target_time - time.perf_counter()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.02))


def bundled_asset_dir() -> Path:
    """资源目录.

    PyInstaller 打包后是 ``_MEIPASS``(包含所有打包资源);
    源码安装时返回项目根的 ``assets/`` 目录(由用户放置 GIF / mp3)。
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    # 源码模式:app.py 在 src/salary_cat/,上 2 级 = 项目根,再 + 'assets'
    project_root = Path(__file__).resolve().parent.parent.parent
    return project_root / "assets"


def resolve_optional_asset(path: str | Path, extra_dirs: Sequence[Path]) -> Path:
    """解析可选资源(音乐),找不到则原样返回. 拒绝符号链接."""
    requested = Path(path)
    if requested.exists():
        if requested.is_symlink():
            raise ValueError(
                f"Refusing to follow symlink: {requested} "
                "(use the target file directly)"
            )
        return requested.resolve()
    for directory in (Path.cwd(), *extra_dirs):
        candidate = (directory / requested.name).resolve()
        if candidate.exists():
            if candidate.is_symlink():
                raise ValueError(
                    f"Refusing to follow symlink: {candidate} "
                    "(use the target file directly)"
                )
            return candidate
    return requested


def resolve_lyric_path(
    explicit: str | None,
    gif_path: Path,
    extra_dirs: Sequence[Path],
) -> Path | None:
    """定位 LRC 歌词文件.

    优先级:
    1. 显式传入的 ``explicit``(若存在)
    2. 与 GIF 同名的 ``<stem>.lrc`` / ``<stem>.LRC``
       搜索位置:cwd、``extra_dirs``、GIF 所在目录

    找不到返回 None,而不是抛错(歌词是可选功能)。
    拒绝符号链接。
    """
    if explicit:
        requested = Path(explicit)
        if requested.exists():
            if requested.is_symlink():
                raise ValueError(
                    f"Refusing to follow symlink: {requested} "
                    "(use the target file directly)"
                )
            return requested.resolve()
        # 显式指定但不存在,按"找不到"处理而非抛错
        return None
    stem = gif_path.stem  # cat.GIF -> cat
    for directory in (Path.cwd(), *extra_dirs, gif_path.parent):
        for ext in (".lrc", ".LRC"):
            candidate = (directory / f"{stem}{ext}").resolve()
            if candidate.exists():
                if candidate.is_symlink():
                    raise ValueError(
                        f"Refusing to follow symlink: {candidate} "
                        "(use the target file directly)"
                    )
                return candidate
    return None


def _run_loop(
    renderer: TerminalRenderer,
    frames: list[GifFrame],
    args: argparse.Namespace,
    lyrics: list[LyricLine] | None = None,
    clock: PlaybackClock | None = None,
) -> int:
    """主循环:帧调度、终端尺寸监听、FPS 计算、歌词同步."""
    rendered_frames: list[RenderedFrame] = []
    image_width = 0
    cached_terminal_size: tuple[int, int] | None = None
    frame_index = 0
    next_frame_at = time.perf_counter()
    timestamps: deque[float] = deque(maxlen=120)
    use_cat_defaults = is_original_cat_gif(Path(args.gif))
    message = ""
    if not args.no_message:
        message = args.message if args.message is not None else (
            LOVE_MESSAGE if use_cat_defaults else ""
        )
    if clock is None:
        clock = PlaybackClock()
        clock.start()
    while True:
        terminal_size = renderer.terminal_size()
        if terminal_size != cached_terminal_size:
            cached_terminal_size = terminal_size
            renderer.clear()
            rendered_frames, image_width = prerender_for_terminal(
                frames,
                renderer,
                terminal_size,
                dither=args.dither,
                dither_levels=args.dither_levels,
                margin_rows=args.margin_rows,
                alpha_threshold=args.alpha_threshold,
                smooth=args.smooth,
                scale=args.scale,
            )
            renderer.reset_buffer()
            frame_index %= len(rendered_frames)
            next_frame_at = time.perf_counter()
        now = time.perf_counter()
        timestamps.append(now)
        while timestamps and now - timestamps[0] > 1.0:
            timestamps.popleft()
        fps = (
            len(timestamps) / max(0.001, now - timestamps[0])
            if len(timestamps) > 1
            else 0.0
        )
        # 歌词同步:仅当提供 lyrics 且未禁用时显示
        # offset > 0 → 歌词延后出现(在 LRC 中向前查更早的歌词)
        # offset < 0 → 歌词提前出现(在 LRC 中向后查更晚的歌词)
        lyric_line: str | None = None
        if lyrics and not args.no_lyrics:
            adjusted_ms = clock.elapsed_ms() - args.lyrics_offset
            current = find_current_line(lyrics, adjusted_ms)
            if current is not None:
                lyric_line = current.text
        frame = rendered_frames[frame_index]
        screen = renderer.compose_screen(
            frame.lines,
            image_width,
            message,
            show_fps=args.fps,
            fps=fps,
            vertical_margin=args.margin_rows,
            lyric_line=lyric_line,
        )
        renderer.draw(screen, full_redraw=True)
        frame_index = (frame_index + 1) % len(rendered_frames)
        next_frame_at += frame.duration
        if next_frame_at < time.perf_counter() - 0.1:
            next_frame_at = time.perf_counter()
        sleep_until(next_frame_at)


def main(argv: Sequence[str] | None = None) -> int:
    """主入口:解析参数、加载资源、启动循环、保证清理."""
    args = parse_args(argv)
    asset_dir = bundled_asset_dir()
    gif_path = resolve_gif_path(Path(args.gif), extra_dirs=(asset_dir,))
    frames = load_gif(gif_path)
    if not args.no_trim:
        frames = crop_frames_to_content(frames)
    renderer = TerminalRenderer(
        background=BACKGROUND,
        block_mode="half" if args.half_block else "solid",
    )
    audio: AudioPlayer | None = None
    if not args.no_music and (args.music is not None or is_original_cat_gif(gif_path)):
        music_name = args.music if args.music is not None else DEFAULT_MUSIC
        music_path = resolve_optional_asset(music_name, extra_dirs=(asset_dir,))
        audio = AudioPlayer(music_path)
    # 歌词:可选,找不到/--no-lyrics 时为 None
    lyrics: list[LyricLine] | None = None
    if not args.no_lyrics:
        lrc_path = resolve_lyric_path(args.lrc, gif_path, extra_dirs=(asset_dir,))
        if lrc_path is not None:
            try:
                lyrics = parse_lrc(lrc_path)
                if not lyrics:
                    lyrics = None
            except FileNotFoundError:
                lyrics = None
    # 时钟必须先于 audio 启动,让 t=0 与音频起点对齐
    clock = PlaybackClock()
    clock.start()
    try:
        if audio is not None:
            audio.start()
        renderer.enter()
        return _run_loop(renderer, frames, args, lyrics=lyrics, clock=clock)
    except KeyboardInterrupt:
        return 0
    finally:
        if audio is not None:
            audio.stop()
        renderer.exit()


if __name__ == "__main__":
    sys.exit(main())
