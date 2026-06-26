"""gif_loader 模块的测试 - 覆盖 GIF 加载、尺寸适配、抖动、裁剪."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

from salary_cat.gif_loader import (
    GifFrame,
    clean_alpha,
    crop_frames_to_content,
    fit_size,
    load_gif,
    prepare_frames,
    resolve_gif_path,
)


class TestLoadGif:
    def test_load_gif_returns_frame_count(self, tiny_gif: Path) -> None:
        frames = load_gif(tiny_gif)
        assert len(frames) == 1

    def test_load_gif_returns_gifframe_instances(self, tiny_gif: Path) -> None:
        frames = load_gif(tiny_gif)
        assert all(isinstance(f, GifFrame) for f in frames)

    def test_load_gif_frames_are_rgba(self, tiny_gif: Path) -> None:
        frames = load_gif(tiny_gif)
        assert frames[0].image.mode == "RGBA"

    def test_load_gif_returns_positive_duration(self, tiny_gif: Path) -> None:
        frames = load_gif(tiny_gif)
        assert frames[0].duration > 0

    def test_load_gif_two_frames(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        assert len(frames) == 2

    def test_load_gif_uses_provided_duration(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        # 50ms -> 0.05s
        assert frames[0].duration == pytest.approx(0.05, rel=1e-3)

    def test_load_gif_duration_has_minimum_floor(self, tmp_path: Path) -> None:
        """duration=0 应当被强制设为最低 0.02s."""
        frame = Image.new("RGBA", (1, 1), (255, 0, 0, 255))
        path = tmp_path / "zero_dur.gif"
        frame.save(path, format="GIF", duration=0)
        frames = load_gif(path)
        assert frames[0].duration >= 0.02

    def test_load_gif_raises_filenotfound(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope.gif"
        with pytest.raises(FileNotFoundError):
            load_gif(missing)

    def test_load_gif_raises_on_non_gif(self, tmp_path: Path) -> None:
        """非 GIF 文件应抛出 PIL 异常(包装为 OSError 子类)."""
        text = tmp_path / "not.gif"
        text.write_text("hello")
        with pytest.raises((OSError, ValueError)):
            load_gif(text)


# ------------------- M1: GIF 资源上限 -------------------


def _fake_image_open(size: tuple[int, int], n_frames: int):
    """构造一个 mock,模拟 PIL.Image.open 的 context manager 接口."""
    from unittest.mock import MagicMock

    image = MagicMock()
    image.size = size
    image.n_frames = n_frames
    image.__enter__ = MagicMock(return_value=image)
    image.__exit__ = MagicMock(return_value=False)
    return image


class TestLoadGifResourceLimits:
    """P1-M1:防止恶意/超大 GIF 资源耗尽(DoS)."""

    def test_oversize_pixel_count_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """像素总数超过 MAX_PIXELS 应抛 ValueError."""
        from salary_cat import gif_loader
        from salary_cat.gif_loader import MAX_PIXELS, load_gif

        # 模拟一个 10000x10000 = 1 亿像素的图(默认上限 5000 万)
        fake = _fake_image_open((10_000, 10_000), 1)
        monkeypatch.setattr(gif_loader.Image, "open", lambda _: fake)

        gif_path = tmp_path / "huge.gif"
        gif_path.write_bytes(b"\x00")  # 占位,PIL 路径被 mock

        assert 10_000 * 10_000 > MAX_PIXELS
        with pytest.raises(ValueError, match="too large"):
            load_gif(gif_path)

    def test_too_many_frames_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """帧数超过 MAX_FRAMES 应抛 ValueError."""
        from salary_cat import gif_loader
        from salary_cat.gif_loader import MAX_FRAMES, load_gif

        fake = _fake_image_open((10, 10), MAX_FRAMES + 1)
        monkeypatch.setattr(gif_loader.Image, "open", lambda _: fake)

        gif_path = tmp_path / "many.gif"
        gif_path.write_bytes(b"\x00")

        with pytest.raises(ValueError, match="too many frames"):
            load_gif(gif_path)

    def test_at_pixel_limit_accepted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """像素数恰为上限时应接受(边界值)."""
        from salary_cat import gif_loader
        from salary_cat.gif_loader import MAX_PIXELS, load_gif

        # 找到平方根最接近 MAX_PIXELS 的尺寸对
        import math

        side = int(math.isqrt(MAX_PIXELS))
        # MAX_PIXELS 必须是 side*side;若不是,取 floor(sqrt) 保证不超
        side = int(math.isqrt(MAX_PIXELS))
        assert side * side <= MAX_PIXELS

        # 由于 max 等于 MAX_PIXELS 是非必要精确,只要 <= MAX_PIXELS 就通过
        fake = _fake_image_open((side, side), 1)
        monkeypatch.setattr(gif_loader.Image, "open", lambda _: fake)
        monkeypatch.setattr(
            gif_loader, "ImageSequence", MagicMock(Iterator=lambda _: iter([]))
        )

        gif_path = tmp_path / "limit.gif"
        gif_path.write_bytes(b"\x00")

        # 此时 frames 为空,会触发 "No frames" — 但不应触发 "too large"
        with pytest.raises(ValueError, match="No frames"):
            load_gif(gif_path)

    def test_within_limits_accepted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """未超限的 GIF 正常加载."""
        from salary_cat import gif_loader
        from salary_cat.gif_loader import load_gif

        fake = _fake_image_open((100, 100), 5)
        monkeypatch.setattr(gif_loader.Image, "open", lambda _: fake)
        monkeypatch.setattr(
            gif_loader, "ImageSequence", MagicMock(Iterator=lambda _: iter([]))
        )

        gif_path = tmp_path / "ok.gif"
        gif_path.write_bytes(b"\x00")

        with pytest.raises(ValueError, match="No frames"):
            load_gif(gif_path)  # 空 frames 触发 "No frames" 而非资源错误

    def test_max_pixels_is_a_reasonable_default(self) -> None:
        """MAX_PIXELS 应有合理的默认(>100 万,防止误设过紧)."""
        from salary_cat.gif_loader import MAX_PIXELS

        assert MAX_PIXELS >= 1_000_000  # 至少 1MP

    def test_max_frames_is_a_reasonable_default(self) -> None:
        """MAX_FRAMES 应有合理的默认(>=100,允许标准动画)."""
        from salary_cat.gif_loader import MAX_FRAMES

        assert MAX_FRAMES >= 100


class TestResolveGifPath:
    def test_resolve_gif_path_finds_in_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "salary_cat.gif"
        target.write_bytes(b"x")
        monkeypatch.chdir(tmp_path)
        resolved = resolve_gif_path("salary_cat.gif")
        assert resolved == target

    def test_resolve_gif_path_case_insensitive_uppercase(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "salary_cat.GIF"
        target.write_bytes(b"x")
        monkeypatch.chdir(tmp_path)
        resolved = resolve_gif_path("salary_cat.gif")
        assert resolved == target

    def test_resolve_gif_path_searches_extra_dirs(self, tmp_path: Path) -> None:
        target = tmp_path / "extra" / "salary_cat.gif"
        target.parent.mkdir()
        target.write_bytes(b"x")
        resolved = resolve_gif_path("salary_cat.gif", extra_dirs=(target.parent,))
        assert resolved == target

    def test_resolve_gif_path_raises_when_missing(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            resolve_gif_path("nope.gif")

    def test_resolve_gif_path_returns_existing_path(self, tmp_path: Path) -> None:
        target = tmp_path / "explicit.gif"
        target.write_bytes(b"x")
        assert resolve_gif_path(target) == target

    def test_resolve_gif_path_finds_in_extra_dir_when_cwd_empty(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """cwd 没有目标 GIF,但 extra_dirs 里有 — 应仍能解析."""
        # 切到空目录
        empty = tmp_path / "empty"
        empty.mkdir()
        monkeypatch.chdir(empty)
        # extra_dirs 中放目标
        target_dir = tmp_path / "assets"
        target_dir.mkdir()
        target = target_dir / "salary_cat.gif"
        target.write_bytes(b"x")
        resolved = resolve_gif_path("salary_cat.gif", extra_dirs=(target_dir,))
        assert resolved == target


class TestCropFramesToContent:
    def test_crop_no_padding_unchanged(self, tiny_gif: Path) -> None:
        frames = load_gif(tiny_gif)
        cropped = crop_frames_to_content(frames)
        assert cropped[0].image.size == frames[0].image.size

    def test_crop_trims_transparent(self, tiny_gif_padded: Path) -> None:
        frames = load_gif(tiny_gif_padded)
        # 原始 4x4,内 2x2 红色实心带 1px 透明边
        assert frames[0].image.size == (4, 4)
        cropped = crop_frames_to_content(frames)
        # 裁剪后应为 2x2
        assert cropped[0].image.size == (2, 2)

    def test_crop_preserves_duration(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        cropped = crop_frames_to_content(frames)
        assert cropped[0].duration == frames[0].duration

    def test_crop_handles_empty_input(self) -> None:
        assert crop_frames_to_content([]) == []


class TestFitSize:
    def test_fit_size_respects_terminal_width(self) -> None:
        # 源 100x100,终端 50 列,半块高度足够 -> 宽应 <= 50
        w, h = fit_size((100, 100), (50, 50), reserved_rows=1)
        assert w <= 50
        assert w >= 1
        assert h >= 1

    def test_fit_size_respects_terminal_height(self) -> None:
        # 源 100x100,终端 100x5,半块 -> 像素高度约 8
        # 所以 h(像素) / 2 <= 4 (保留 1 行 footer 后)
        w, h = fit_size((100, 100), (100, 5), reserved_rows=1)
        # h 像素 / 2 应 <= (5 - 1) = 4
        assert h <= 8

    def test_fit_size_scale_factor_shrinks(self) -> None:
        w1, _ = fit_size((100, 100), (100, 100), scale_factor=1.0)
        w2, _ = fit_size((100, 100), (100, 100), scale_factor=0.5)
        assert w2 < w1

    def test_fit_size_returns_positive_dimensions(self) -> None:
        w, h = fit_size((10, 10), (5, 5))
        assert w >= 1
        assert h >= 1

    def test_fit_size_reserved_rows(self) -> None:
        # 预留行越多,可用像素高度越低
        _, h1 = fit_size((100, 100), (100, 20), reserved_rows=1)
        _, h2 = fit_size((100, 100), (100, 20), reserved_rows=10)
        assert h2 < h1


class TestPrepareFrames:
    def test_prepare_frames_resizes_to_target(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        prepared = prepare_frames(frames, (4, 4))
        for pf in prepared:
            assert pf.image.size == (4, 4)

    def test_prepare_frames_preserves_frame_count(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        prepared = prepare_frames(frames, (4, 4))
        assert len(prepared) == len(frames)

    def test_prepare_frames_preserves_duration(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        prepared = prepare_frames(frames, (4, 4))
        for orig, prepped in zip(frames, prepared):
            assert orig.duration == prepped.duration

    def test_prepare_frames_smooth_uses_lanczos(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        sharp = prepare_frames(frames, (10, 10), smooth=False)
        smooth = prepare_frames(frames, (10, 10), smooth=True)
        # 平滑与锐利缩放对非一致图像应有像素差异
        assert sharp[0].image.tobytes() != smooth[0].image.tobytes()

    def test_prepare_frames_with_background_rgba_to_rgb(
        self, two_frame_gif: Path
    ) -> None:
        frames = load_gif(two_frame_gif)
        prepared = prepare_frames(frames, (4, 4), background=(0, 0, 0))
        # 指定背景后,合成结果应为 RGB
        assert prepared[0].image.mode == "RGB"

    def test_prepare_frames_without_background_stays_rgba(
        self, two_frame_gif: Path
    ) -> None:
        frames = load_gif(two_frame_gif)
        prepared = prepare_frames(frames, (4, 4))
        assert prepared[0].image.mode == "RGBA"

    def test_prepare_frames_alpha_threshold(self, two_frame_gif: Path) -> None:
        frames = load_gif(two_frame_gif)
        # alpha_threshold=0 保留所有像素,255 全部清除
        full = prepare_frames(frames, (4, 4), alpha_threshold=0)
        empty = prepare_frames(frames, (4, 4), alpha_threshold=255)
        full_alpha = full[0].image.getchannel("A").getbbox()
        empty_alpha = empty[0].image.getchannel("A").getbbox()
        assert full_alpha is not None
        assert empty_alpha is None

    def test_prepare_frames_dither_changes_pixels(
        self, tmp_path: Path
    ) -> None:
        """抖动应把非量化友好的颜色重新分布,产出与无抖动不同的像素."""
        # 灰度渐变是抖动最明显的输入:128 等不能被 4 级量化的值
        gradient = Image.new("RGBA", (16, 16))
        gradient.putdata(
            tuple((i * 16 % 256, i * 16 % 256, i * 16 % 256, 255) for i in range(16 * 16))
        )
        gif_path = tmp_path / "gradient.gif"
        gradient.save(gif_path, format="GIF", duration=100)
        frames = load_gif(gif_path)
        no_dither = prepare_frames(frames, (16, 16), dither=False)
        dithered = prepare_frames(frames, (16, 16), dither=True, dither_levels=4)
        assert no_dither[0].image.tobytes() != dithered[0].image.tobytes()


class TestCleanAlpha:
    @staticmethod
    def _alpha_values(alpha: Image.Image) -> list[int]:
        return list(alpha.tobytes())

    def test_clean_alpha_threshold_zero_keeps_all(self) -> None:
        alpha = Image.new("L", (2, 2), 1)  # 最低非零值
        cleaned = clean_alpha(alpha, threshold=0)
        # 全部 < 0 不可能,threshold 0 时全部被保留
        assert self._alpha_values(cleaned) == [255, 255, 255, 255]

    def test_clean_alpha_threshold_255_clears_all(self) -> None:
        alpha = Image.new("L", (2, 2), 254)
        cleaned = clean_alpha(alpha, threshold=255)
        assert self._alpha_values(cleaned) == [0, 0, 0, 0]

    def test_clean_alpha_threshold_middle(self) -> None:
        alpha = Image.new("L", (2, 2))
        alpha.putdata([100, 200, 50, 250])
        cleaned = clean_alpha(alpha, threshold=150)
        # < 150 清零,>= 150 保留
        assert self._alpha_values(cleaned) == [0, 255, 0, 255]

    def test_clean_alpha_clamps_threshold(self) -> None:
        alpha = Image.new("L", (1, 1), 100)
        # 阈值 9999 应被钳到 255,等价于全清
        cleaned = clean_alpha(alpha, threshold=9999)
        assert self._alpha_values(cleaned) == [0]
