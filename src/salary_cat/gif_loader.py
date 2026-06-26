"""GIF 文件加载、帧处理和缩放.

参考项目: https://github.com/Einswen/SalaryCat
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageSequence

# 月薪喵默认别名(大小写不敏感)
GIF_ALIASES: dict[str, tuple[str, ...]] = {
    "salary_cat.gif": (
        "salary_cat.gif",
        "salary_cat.GIF",
        "SALARY_CAT.GIF",
        "cat.gif",
        "cat.GIF",
        "CAT.GIF",
    ),
    "maltese.gif": (
        "maltese.gif",
        "Maltese.gif",
        "MALTESE.GIF",
    ),
}

# 帧间最小间隔,避免过快刷新把 CPU 跑满
MIN_FRAME_DURATION = 0.02

# 资源上限(防 DoS / 内存耗尽)
# 5000 万像素 ≈ 7071x7071,远超任何合理终端动画
MAX_PIXELS = 50_000_000
MAX_FRAMES = 2000


@dataclass(frozen=True)
class GifFrame:
    """GIF 中的一帧,包含 RGBA 图像和停留时长(秒)."""

    image: Image.Image
    duration: float


def _check_not_symlink(path: Path) -> None:
    """若路径是符号链接则抛 ValueError,防止诱导用户打开指向敏感文件.

    Windows 上 ``is_symlink()`` 对真实 symlink 仍能正确判断;
    对 .lnk 快捷方式返回 False(.lnk 是普通文件),不在本守卫范围内。
    """
    if path.is_symlink():
        raise ValueError(
            f"Refusing to follow symlink: {path} (use the target file directly)"
        )


def resolve_gif_path(
    path: str | Path = "salary_cat.gif",
    extra_dirs: Sequence[Path] = (),
) -> Path:
    """定位 GIF 路径.

    优先使用传入的 path 本身,若不存在则在 cwd / extra_dirs 中按
    :data:`GIF_ALIASES` 大小写不敏感匹配。
    始终返回绝对路径,避免相对路径在不同 cwd 下比较时不等。
    拒绝符号链接,防止攻击者诱导用户用 symlink 把敏感文件喂给程序。
    """
    requested = Path(path)
    if requested.exists():
        _check_not_symlink(requested)
        return requested.resolve()
    candidates = GIF_ALIASES.get(requested.name, (requested.name,))
    for directory in (Path.cwd(), *extra_dirs):
        for candidate in candidates:
            candidate_path = (directory / candidate).resolve()
            if candidate_path.exists():
                _check_not_symlink(candidate_path)
                return candidate_path
    raise FileNotFoundError(f"GIF file not found: {requested}")


def load_gif(path: str | Path) -> list[GifFrame]:
    """读取 GIF 文件,返回所有帧的 RGBA 表示和停留时长.

    资源上限:
    - 总像素数 ≤ :data:`MAX_PIXELS`
    - 总帧数 ≤ :data:`MAX_FRAMES`
    超限会抛 :class:`ValueError`,防止恶意/超大 GIF 耗尽内存。
    """
    gif_path = Path(path)
    frames: list[GifFrame] = []
    with Image.open(gif_path) as image:
        width, height = image.size
        pixel_count = width * height
        if pixel_count > MAX_PIXELS:
            raise ValueError(
                f"GIF too large: {width}x{height} = {pixel_count:,} pixels "
                f"(max {MAX_PIXELS:,})"
            )
        n_frames = getattr(image, "n_frames", 1)
        if n_frames > MAX_FRAMES:
            raise ValueError(
                f"GIF has too many frames: {n_frames} (max {MAX_FRAMES})"
            )
        for frame in ImageSequence.Iterator(image):
            duration_ms = frame.info.get("duration", image.info.get("duration", 100))
            duration = max(float(duration_ms) / 1000.0, MIN_FRAME_DURATION)
            frames.append(GifFrame(frame.convert("RGBA").copy(), duration))
    if not frames:
        raise ValueError(f"No frames found in GIF: {gif_path}")
    return frames


def crop_frames_to_content(frames: Iterable[GifFrame]) -> list[GifFrame]:
    """裁掉帧周围的透明边,使动画更紧凑."""
    frame_list = list(frames)
    if not frame_list:
        return frame_list
    boxes = [frame.image.getchannel("A").getbbox() for frame in frame_list]
    valid_boxes = [box for box in boxes if box is not None]
    if not valid_boxes:
        return frame_list
    left = min(box[0] for box in valid_boxes)
    top = min(box[1] for box in valid_boxes)
    right = max(box[2] for box in valid_boxes)
    bottom = max(box[3] for box in valid_boxes)
    source_width, source_height = frame_list[0].image.size
    if (left, top, right, bottom) == (0, 0, source_width, source_height):
        return frame_list
    return [
        GifFrame(frame.image.crop((left, top, right, bottom)), frame.duration)
        for frame in frame_list
    ]


def fit_size(
    source_size: tuple[int, int],
    terminal_size: tuple[int, int],
    reserved_rows: int = 1,
    scale_factor: float = 1.0,
) -> tuple[int, int]:
    """按终端尺寸和预留行计算适配后的像素尺寸.

    半块字符高度 = 2 像素,行数 × 2 才是像素高度。
    """
    source_width, source_height = source_size
    terminal_columns, terminal_rows = terminal_size
    available_width = max(1, terminal_columns)
    available_pixel_height = max(1, (terminal_rows - reserved_rows) * 2)
    fit_scale = min(
        available_width / max(1, source_width),
        available_pixel_height / max(1, source_height),
    )
    scale = fit_scale * max(0.1, min(1.0, float(scale_factor)))
    width = max(1, int(source_width * scale))
    height = max(1, int(source_height * scale))
    return width, height


def clean_alpha(alpha: Image.Image, threshold: int) -> Image.Image:
    """按阈值把 alpha 通道二值化,低于阈值的像素完全透明."""
    threshold = max(0, min(255, int(threshold)))
    return alpha.point(lambda value: 255 if value >= threshold else 0)


def floyd_steinberg_dither(image: Image.Image, levels: int = 32) -> Image.Image:
    """对 RGB 图像执行 Floyd-Steinberg 抖动,生成更平滑的渐变."""
    levels = max(2, min(256, int(levels)))
    rgb = image.convert("RGB")
    width, height = rgb.size
    pixels = [
        [list(rgb.getpixel((x, y))) for x in range(width)]
        for y in range(height)
    ]
    step = 255.0 / (levels - 1)

    def quantize(value: float) -> int:
        return int(round(value / step) * step)

    def add_error(x: int, y: int, error: list[float], factor: float) -> None:
        if 0 <= x < width and 0 <= y < height:
            target = pixels[y][x]
            for channel in range(3):
                target[channel] += error[channel] * factor

    for y in range(height):
        for x in range(width):
            old = pixels[y][x]
            new = [max(0, min(255, quantize(value))) for value in old]
            pixels[y][x] = new
            error = [old[channel] - new[channel] for channel in range(3)]
            add_error(x + 1, y, error, 7 / 16)
            add_error(x - 1, y + 1, error, 3 / 16)
            add_error(x, y + 1, error, 5 / 16)
            add_error(x + 1, y + 1, error, 1 / 16)
    dithered = Image.new("RGB", rgb.size)
    pixel_data: list[tuple[int, int, int]] = []
    for row in pixels:
        for pixel in row:
            pixel_data.append(
                (
                    max(0, min(255, int(pixel[0]))),
                    max(0, min(255, int(pixel[1]))),
                    max(0, min(255, int(pixel[2]))),
                )
            )
    dithered.putdata(pixel_data)
    return dithered


def prepare_frames(
    frames: Iterable[GifFrame],
    size: tuple[int, int],
    background: tuple[int, int, int] | None = None,
    dither: bool = False,
    dither_levels: int = 32,
    alpha_threshold: int = 200,
    smooth: bool = False,
) -> list[GifFrame]:
    """缩放、抖动、合成背景,产生可直接渲染的帧."""
    prepared: list[GifFrame] = []
    resample = Image.Resampling.LANCZOS if smooth else Image.Resampling.NEAREST
    for frame in frames:
        resized = frame.image.resize(size, resample=resample)
        if background is None:
            rgba = resized.convert("RGBA")
            rgba.putalpha(clean_alpha(rgba.getchannel("A"), alpha_threshold))
            if dither:
                alpha = rgba.getchannel("A")
                rgb = floyd_steinberg_dither(rgba.convert("RGB"), levels=dither_levels)
                rgba = rgb.convert("RGBA")
                rgba.putalpha(alpha)
            prepared.append(GifFrame(rgba, frame.duration))
        else:
            composed = Image.new("RGBA", resized.size, (*background, 255))
            composed.alpha_composite(resized)
            rgb = composed.convert("RGB")
            if dither:
                rgb = floyd_steinberg_dither(rgb, levels=dither_levels)
            prepared.append(GifFrame(rgb, frame.duration))
    return prepared
