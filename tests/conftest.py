"""pytest 共享 fixtures.

提供动态生成的最小 GIF 文件,所有测试无需依赖真实资源。
pytest 配置见 pyproject.toml 的 [tool.pytest.ini_options]。
"""
from __future__ import annotations

import io
from pathlib import Path
from typing import Iterable

import pytest
from PIL import Image


def _save_gif(frames: list[Image.Image], durations: Iterable[int]) -> bytes:
    """把帧列表编码为 GIF 字节流."""
    durations = list(durations)
    buffer = io.BytesIO()
    frames[0].save(
        buffer,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        transparency=0,
        disposal=2,
    )
    return buffer.getvalue()


def _make_solid_frame(width: int, height: int, color: tuple[int, int, int, int]) -> Image.Image:
    return Image.new("RGBA", (width, height), color)


def _make_padded_solid_frame(
    inner: tuple[int, int, int, int],
    inner_size: tuple[int, int],
    pad: int,
) -> Image.Image:
    """创建带透明边的帧,内部区域为实心色块."""
    width, height = inner_size[0] + 2 * pad, inner_size[1] + 2 * pad
    frame = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    inner_img = Image.new("RGBA", inner_size, inner)
    frame.paste(inner_img, (pad, pad))
    return frame


@pytest.fixture
def tmp_gif_dir(tmp_path: Path) -> Path:
    """返回临时目录,供测试在 cwd 模拟文件查找."""
    return tmp_path


@pytest.fixture
def tiny_gif(tmp_path: Path) -> Path:
    """1x1 单帧红色 GIF."""
    frame = _make_solid_frame(1, 1, (255, 0, 0, 255))
    data = _save_gif([frame], [100])
    path = tmp_path / "tiny.gif"
    path.write_bytes(data)
    return path


@pytest.fixture
def tiny_gif_padded(tmp_path: Path) -> Path:
    """4x4 帧,内部 2x2 红色实心,外围 1 像素透明边."""
    frame = _make_padded_solid_frame((255, 0, 0, 255), (2, 2), 1)
    data = _save_gif([frame], [100])
    path = tmp_path / "padded.gif"
    path.write_bytes(data)
    return path


@pytest.fixture
def two_frame_gif(tmp_path: Path) -> Path:
    """2x2 大小、2 帧不同颜色的 GIF,每帧 50ms."""
    red = _make_solid_frame(2, 2, (255, 0, 0, 255))
    blue = _make_solid_frame(2, 2, (0, 0, 255, 255))
    data = _save_gif([red, blue], [50, 50])
    path = tmp_path / "two_frame.gif"
    path.write_bytes(data)
    return path


@pytest.fixture
def solid_red_image() -> Image.Image:
    """2x2 纯红 RGBA 图像(非 GIF)."""
    return _make_solid_frame(2, 2, (255, 0, 0, 255))


@pytest.fixture
def solid_transparent_image() -> Image.Image:
    """2x2 全透明 RGBA 图像."""
    return _make_solid_frame(2, 2, (0, 0, 0, 0))


@pytest.fixture
def mock_stdout() -> io.StringIO:
    """提供可读取的 StringIO 替代 stdout."""
    return io.StringIO()


@pytest.fixture
def simple_lrc(tmp_path: Path) -> Path:
    """3 行歌词,5 秒周期."""
    content = (
        "[00:00.00]月薪喵\n"
        "[00:02.00]我真的特别爱你\n"
        "[00:04.00]小猫陪我到天明\n"
    )
    path = tmp_path / "simple.lrc"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def multi_timestamp_lrc(tmp_path: Path) -> Path:
    """同一行有多个时间标签(LRC 标准允许)."""
    content = (
        "[00:00.00][00:10.00]重复句\n"
        "[00:03.00]第二行\n"
    )
    path = tmp_path / "multi.lrc"
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def malformed_lrc(tmp_path: Path) -> Path:
    """含无效行和注释,解析应跳过非时间标签行."""
    content = (
        "# 这是注释\n"
        "[ar:月薪喵]\n"  # 元数据,无歌词
        "[00:00.00]有效歌词\n"
        "garbage line\n"
        "[invalid format]\n"
        "[00:05.00]另一行\n"
    )
    path = tmp_path / "malformed.lrc"
    path.write_text(content, encoding="utf-8")
    return path
