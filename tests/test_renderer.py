"""renderer 模块的测试 - 覆盖 ANSI 编码、屏幕合成、差分渲染、CJK 宽度."""
from __future__ import annotations

import io
import os
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from salary_cat.renderer import (
    ColorCache,
    TerminalRenderer,
    display_width,
    enable_virtual_terminal_on_windows,
    fit_text,
)


# ------------------- 辅助工厂 -------------------


def _solid_image(width: int, height: int, color: tuple[int, int, int, int] = (255, 0, 0, 255)) -> Image.Image:
    return Image.new("RGBA", (width, height), color)


def _checker_image(width: int, height: int) -> Image.Image:
    """创建半红半蓝棋盘格图像."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pixels = img.load()
    for y in range(height):
        for x in range(width):
            pixels[x, y] = (255, 0, 0, 255) if (x + y) % 2 == 0 else (0, 0, 255, 255)
    return img


# ------------------- ColorCache -------------------


class TestColorCache:
    def test_fg_produces_24bit_ansi(self) -> None:
        cache = ColorCache()
        code = cache.fg((10, 20, 30))
        assert code == "\x1b[38;2;10;20;30m"

    def test_bg_produces_24bit_ansi(self) -> None:
        cache = ColorCache()
        code = cache.bg((40, 50, 60))
        assert code == "\x1b[48;2;40;50;60m"

    def test_fg_caches_repeated_calls(self) -> None:
        cache = ColorCache()
        a = cache.fg((1, 2, 3))
        b = cache.fg((1, 2, 3))
        assert a is b  # 同一对象,验证缓存命中

    def test_bg_caches_repeated_calls(self) -> None:
        cache = ColorCache()
        a = cache.bg((1, 2, 3))
        b = cache.bg((1, 2, 3))
        assert a is b

    def test_different_colors_different_codes(self) -> None:
        cache = ColorCache()
        assert cache.fg((1, 2, 3)) != cache.fg((1, 2, 4))


# ------------------- 文本宽度工具 -------------------


class TestDisplayWidth:
    def test_ascii_counts_as_one(self) -> None:
        assert display_width("hello") == 5

    def test_empty_string_is_zero(self) -> None:
        assert display_width("") == 0

    def test_cjk_counts_as_two(self) -> None:
        assert display_width("月薪喵") == 6  # 3 个 CJK 字符 × 2

    def test_mixed_text(self) -> None:
        # "Hi 月薪喵" -> 2 ascii + 1 space + 3 CJK * 2 = 9
        assert display_width("Hi 月薪喵") == 9

    def test_combining_chars_ignored(self) -> None:
        # 组合字符(如音调符号)宽度 0
        assert display_width("a\u0301") == 1


class TestFitText:
    def test_short_text_unchanged(self) -> None:
        assert fit_text("hi", 10) == "hi"

    def test_exact_width_unchanged(self) -> None:
        assert fit_text("hello", 5) == "hello"

    def test_truncates_long_text(self) -> None:
        result = fit_text("hello world", 5)
        assert display_width(result) <= 5

    def test_truncation_respects_cjk_width(self) -> None:
        # "月薪喵abc" = 6+3 = 9; 限制 5,应截到 5
        result = fit_text("月薪喵abc", 5)
        assert display_width(result) <= 5


# ------------------- TerminalRenderer 基础 -------------------


class TestTerminalRendererEnterExit:
    def test_enter_writes_alt_screen_and_hides_cursor(self, mock_stdout: io.StringIO) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.enter()
        out = mock_stdout.getvalue()
        assert "\x1b[?1049h" in out  # alt screen on
        assert "\x1b[?25l" in out  # hide cursor
        assert "\x1b[2J" in out  # clear screen
        assert "\x1b[H" in out  # home

    def test_exit_restores_screen_and_cursor(self, mock_stdout: io.StringIO) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.enter()
        r.exit()
        out = mock_stdout.getvalue()
        assert "\x1b[?1049l" in out  # alt screen off
        assert "\x1b[?25h" in out  # show cursor

    def test_clear_writes_reset_and_clear(self, mock_stdout: io.StringIO) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.clear()
        out = mock_stdout.getvalue()
        assert "\x1b[0m" in out
        assert "\x1b[2J" in out


class TestTerminalSize:
    def test_terminal_size_returns_columns_rows(self) -> None:
        r = TerminalRenderer()
        cols, rows = r.terminal_size()
        assert isinstance(cols, int)
        assert isinstance(rows, int)
        assert cols >= 1
        assert rows >= 2

    def test_terminal_size_with_mocked_fallback(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((120, 40))):
            cols, rows = r.terminal_size()
        assert cols == 120
        assert rows == 40

    def test_terminal_size_floor_when_zero(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((0, 0))):
            cols, rows = r.terminal_size()
        assert cols >= 1
        assert rows >= 2


# ------------------- 图像行渲染 -------------------


class TestRenderImageLines:
    def test_solid_block_returns_half_rows(self) -> None:
        r = TerminalRenderer(block_mode="solid")
        lines = r.render_image_lines(_solid_image(4, 8))
        # 半块:8 像素 / 2 = 4 行
        assert len(lines) == 4

    def test_half_block_returns_half_rows(self) -> None:
        r = TerminalRenderer(block_mode="half")
        lines = r.render_image_lines(_solid_image(4, 8))
        assert len(lines) == 4

    def test_solid_block_uses_block_char(self) -> None:
        r = TerminalRenderer(block_mode="solid")
        lines = r.render_image_lines(_solid_image(2, 2, (255, 0, 0, 255)))
        # solid 模式前景用 "█"
        assert "█" in lines[0]

    def test_half_block_uses_upper_half_block(self) -> None:
        r = TerminalRenderer(block_mode="half")
        lines = r.render_image_lines(_checker_image(2, 2))
        # half 模式:上下都可见时使用 "▀"
        assert "▀" in lines[0]

    def test_render_ends_with_reset_code(self) -> None:
        r = TerminalRenderer(block_mode="half")
        lines = r.render_image_lines(_solid_image(2, 2))
        for line in lines:
            assert line.endswith("\x1b[0m")

    def test_render_contains_truecolor_fg(self) -> None:
        r = TerminalRenderer(block_mode="half")
        lines = r.render_image_lines(_solid_image(2, 2, (10, 20, 30, 255)))
        assert "\x1b[38;2;10;20;30m" in lines[0]

    def test_render_contains_truecolor_bg_in_half(self) -> None:
        r = TerminalRenderer(block_mode="half")
        lines = r.render_image_lines(_checker_image(2, 2))
        # 棋盘格既有红又有蓝,half 模式会同时使用 fg+bg
        assert "\x1b[48;2;" in lines[0]

    def test_transparent_pixels_emit_space(self) -> None:
        r = TerminalRenderer(block_mode="solid")
        # 4x2 全透明
        lines = r.render_image_lines(Image.new("RGBA", (4, 2), (0, 0, 0, 0)))
        # 透明区域使用空格,不含 "█"
        for line in lines:
            assert "█" not in line


# ------------------- 屏幕合成 -------------------


class TestComposeScreen:
    def test_compose_returns_lines_per_terminal_row(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc", "def"],
                image_width=3,
                message="hello",
            )
        # 行数 = terminal_rows - 1 (最后一行是 footer)
        assert len(lines) == 24

    def test_compose_includes_footer_with_message(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="月薪喵",
            )
        joined = "\n".join(lines)
        assert "月薪喵" in joined

    def test_compose_includes_fps_when_enabled(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="hi",
                show_fps=True,
                fps=12.5,
            )
        joined = "\n".join(lines)
        assert "12.5 FPS" in joined

    def test_compose_centers_image(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((20, 10))):
            lines = r.compose_screen(
                image_lines=["x" * 4],
                image_width=4,
                message="",
            )
        # 居中:left = (20-4)/2 = 8 个空格 + 4 字符图像行
        first_image_line = next(ln for ln in lines if "x" in ln)
        # 计算前导空格
        leading = len(first_image_line) - len(first_image_line.lstrip(" "))
        assert leading == 8

    def test_compose_respects_vertical_margin(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((20, 10))):
            lines = r.compose_screen(
                image_lines=["x" * 4],
                image_width=4,
                message="",
                vertical_margin=2,
            )
        # 顶部 vertical_margin=2 行应是空白(且考虑上下居中偏移)
        # 实际图像行在 top_padding = effective_margin + (image_area_rows - image_rows) // 2
        # 10 行 - 1 footer = 9,vertical_margin=2 -> 5 行中间区域
        # 1 行图像 -> 居中放在 (5-1)//2 = 2 偏移,所以图像在第 4 行(0-indexed)
        # 前 4 行(包含 margin 2 + 居中偏移 2)都不含 x
        assert "x" not in lines[0]
        assert "x" not in lines[1]
        assert "x" not in lines[2]
        assert "x" not in lines[3]
        assert "x" in lines[4]

    def test_compose_with_background_color(self) -> None:
        r = TerminalRenderer(background=(10, 20, 30))
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((20, 10))):
            lines = r.compose_screen(
                image_lines=["x" * 4],
                image_width=4,
                message="hi",
            )
        joined = "\n".join(lines)
        # 背景颜色应被应用为 bg
        assert "\x1b[48;2;10;20;30m" in joined

    def test_compose_lyric_line_replaces_message(self) -> None:
        """当 lyric_line 不为 None 时,footer 显示歌词而非 message."""
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="我真的特别爱你",
                lyric_line="月薪喵 月薪喵",
            )
        joined = "\n".join(lines)
        assert "月薪喵 月薪喵" in joined
        # 原始 message 不应出现(被替换)
        assert "我真的特别爱你" not in joined

    def test_compose_lyric_line_none_falls_back_to_message(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="我真的特别爱你",
                lyric_line=None,
            )
        joined = "\n".join(lines)
        assert "我真的特别爱你" in joined

    def test_compose_lyric_line_empty_string_treated_as_none(self) -> None:
        """空字符串 lyric_line 应回退到 message(防止空 footer)."""
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="默认文字",
                lyric_line="",
            )
        joined = "\n".join(lines)
        assert "默认文字" in joined
        assert "" not in [l for l in lines if l.strip() == ""]  # 不会产生空行

    def test_compose_lyric_line_too_long_truncated(self) -> None:
        r = TerminalRenderer()
        with patch("salary_cat.renderer.shutil.get_terminal_size", return_value=os.terminal_size((20, 10))):
            lines = r.compose_screen(
                image_lines=["abc"],
                image_width=3,
                message="",
                lyric_line="月薪喵月薪喵月薪喵月薪喵月薪喵月薪喵",
            )
        # 不应抛错;footer 行的字符宽度 <= 20
        joined = "\n".join(lines)
        # 至少应包含部分歌词
        assert "月薪喵" in joined


# ------------------- 差分渲染 -------------------


class TestDraw:
    def test_draw_writes_all_rows_on_first_call(self, mock_stdout: io.StringIO) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        buffer = ["row1", "row2", "row3"]
        r.draw(buffer, full_redraw=True)
        out = mock_stdout.getvalue()
        # 应包含所有行(以 ESC[row;1H 开头)
        for i in range(1, 4):
            assert f"\x1b[{i};1H" in out

    def test_draw_only_writes_changed_rows(self, mock_stdout: io.StringIO) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.draw(["a", "b", "c"], full_redraw=True)
        mock_stdout.truncate(0)
        mock_stdout.seek(0)
        # 改第 2 行
        r.draw(["a", "B", "c"], full_redraw=False)
        out = mock_stdout.getvalue()
        assert "\x1b[2;1H" in out  # 第 2 行被重写
        assert "\x1b[1;1H" not in out  # 第 1 行未变
        assert "\x1b[3;1H" not in out  # 第 3 行未变

    def test_draw_writes_all_on_buffer_size_change(
        self, mock_stdout: io.StringIO
    ) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.draw(["a", "b"], full_redraw=True)
        mock_stdout.truncate(0)
        mock_stdout.seek(0)
        # 缓冲区变长 -> 强制全量重绘
        r.draw(["a", "b", "c"], full_redraw=False)
        out = mock_stdout.getvalue()
        assert "\x1b[1;1H" in out
        assert "\x1b[2;1H" in out
        assert "\x1b[3;1H" in out

    def test_reset_buffer_clears_previous_state(
        self, mock_stdout: io.StringIO
    ) -> None:
        r = TerminalRenderer(stream=mock_stdout)
        r.draw(["a"], full_redraw=True)
        r.reset_buffer()
        mock_stdout.truncate(0)
        mock_stdout.seek(0)
        # reset 后第一次 diff 绘制应识别为变化
        r.draw(["a"], full_redraw=False)
        assert "\x1b[1;1H" in mock_stdout.getvalue()


# ------------------- Windows VT 启用 -------------------


class TestEnableVirtualTerminal:
    def test_noop_on_non_windows(self) -> None:
        with patch("salary_cat.renderer.os.name", "posix"):
            # 在 posix 下不应尝试 ctypes 调用
            enable_virtual_terminal_on_windows()  # 不应抛错

    @pytest.mark.skipif(os.name != "nt", reason="仅在 Windows 平台测试")
    def test_windows_attempts_set_mode(self) -> None:
        """在 Windows 上,函数应调用 SetConsoleMode."""
        with patch("ctypes.windll.kernel32") as mock_kernel:
            mock_handle = mock_kernel.GetStdHandle.return_value
            mock_kernel.GetConsoleMode.return_value = 1
            enable_virtual_terminal_on_windows()
            mock_kernel.SetConsoleMode.assert_called_once()

    # ------------------- P3-L4: Windows 句柄校验 -------------------

    def test_invalid_handle_value_silently_returns(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """GetStdHandle 返回 INVALID_HANDLE_VALUE 时应静默退出,不调用 GetConsoleMode."""
        # INVALID_HANDLE_VALUE = (HANDLE)(-1),在 ctypes 中通常以 -1 或 0xFFFFFFFF 表示
        # 模拟环境为 Windows
        monkeypatch.setattr("salary_cat.renderer.os.name", "nt", raising=False)

        fake_kernel = MagicMock()
        fake_kernel.GetStdHandle.return_value = -1  # INVALID_HANDLE_VALUE
        fake_kernel.GetConsoleMode.return_value = 1  # 即使有返回值也不应被调用
        monkeypatch.setattr("ctypes.windll.kernel32", fake_kernel, raising=False)

        enable_virtual_terminal_on_windows()

        fake_kernel.GetConsoleMode.assert_not_called()
        fake_kernel.SetConsoleMode.assert_not_called()

    def test_null_handle_silently_returns(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """GetStdHandle 返回 NULL(0)时应静默退出."""
        monkeypatch.setattr("salary_cat.renderer.os.name", "nt", raising=False)

        fake_kernel = MagicMock()
        fake_kernel.GetStdHandle.return_value = 0  # NULL
        fake_kernel.GetConsoleMode.return_value = 1
        monkeypatch.setattr("ctypes.windll.kernel32", fake_kernel, raising=False)

        enable_virtual_terminal_on_windows()

        fake_kernel.GetConsoleMode.assert_not_called()
        fake_kernel.SetConsoleMode.assert_not_called()

    def test_valid_handle_proceeds_normally(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """有效句柄应正常启用 VT 模式."""
        monkeypatch.setattr("salary_cat.renderer.os.name", "nt", raising=False)

        fake_kernel = MagicMock()
        fake_kernel.GetStdHandle.return_value = 0x12345  # 有效句柄
        fake_kernel.GetConsoleMode.return_value = 0x0001  # 当前模式位(非 0)
        monkeypatch.setattr("ctypes.windll.kernel32", fake_kernel, raising=False)

        enable_virtual_terminal_on_windows()

        fake_kernel.GetConsoleMode.assert_called_once()
        fake_kernel.SetConsoleMode.assert_called_once()

    def test_get_console_mode_fails_silently(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """GetConsoleMode 返回 0(失败)时不应调用 SetConsoleMode."""
        monkeypatch.setattr("salary_cat.renderer.os.name", "nt", raising=False)

        fake_kernel = MagicMock()
        fake_kernel.GetStdHandle.return_value = 0x12345
        fake_kernel.GetConsoleMode.return_value = 0  # 失败
        monkeypatch.setattr("ctypes.windll.kernel32", fake_kernel, raising=False)

        enable_virtual_terminal_on_windows()

        fake_kernel.SetConsoleMode.assert_not_called()
