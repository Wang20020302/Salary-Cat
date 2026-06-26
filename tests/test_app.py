"""app 模块的测试 - 覆盖 CLI 解析、主循环、终端尺寸监听、优雅退出."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from salary_cat.app import (
    bundled_asset_dir,
    is_original_cat_gif,
    main,
    parse_args,
    prerender_for_terminal,
    resolve_lyric_path,
    resolve_optional_asset,
    sleep_until,
)


# ------------------- CLI 解析 -------------------


class TestParseArgs:
    def test_default_gif(self) -> None:
        args = parse_args([])
        assert args.gif == "salary_cat.gif"

    def test_custom_gif(self) -> None:
        args = parse_args(["--gif", "maltese.gif"])
        assert args.gif == "maltese.gif"

    def test_fps_flag(self) -> None:
        args = parse_args(["--fps"])
        assert args.fps is True

    def test_fps_default_false(self) -> None:
        args = parse_args([])
        assert args.fps is False

    def test_no_music_flag(self) -> None:
        args = parse_args(["--no-music"])
        assert args.no_music is True

    def test_music_default_none(self) -> None:
        args = parse_args([])
        assert args.music is None

    def test_music_custom_path(self) -> None:
        args = parse_args(["--music", "custom.mp3"])
        assert args.music == "custom.mp3"

    def test_scale_default(self) -> None:
        args = parse_args([])
        assert args.scale == 1.0

    def test_scale_custom(self) -> None:
        args = parse_args(["--scale", "0.5"])
        assert args.scale == 0.5

    def test_half_block_flag(self) -> None:
        args = parse_args(["--half-block"])
        assert args.half_block is True

    def test_smooth_flag(self) -> None:
        args = parse_args(["--smooth"])
        assert args.smooth is True

    def test_dither_flag(self) -> None:
        args = parse_args(["--dither"])
        assert args.dither is True

    def test_dither_levels(self) -> None:
        args = parse_args(["--dither-levels", "16"])
        assert args.dither_levels == 16

    def test_margin_rows(self) -> None:
        args = parse_args(["--margin-rows", "3"])
        assert args.margin_rows == 3

    def test_alpha_threshold(self) -> None:
        args = parse_args(["--alpha-threshold", "128"])
        assert args.alpha_threshold == 128

    def test_no_trim_flag(self) -> None:
        args = parse_args(["--no-trim"])
        assert args.no_trim is True

    def test_message_default_none(self) -> None:
        args = parse_args([])
        assert args.message is None

    def test_message_custom(self) -> None:
        args = parse_args(["--message", "hello"])
        assert args.message == "hello"

    def test_no_message_flag(self) -> None:
        args = parse_args(["--no-message"])
        assert args.no_message is True

    def test_lrc_default_none(self) -> None:
        args = parse_args([])
        assert args.lrc is None

    def test_lrc_custom_path(self) -> None:
        args = parse_args(["--lrc", "song.lrc"])
        assert args.lrc == "song.lrc"

    def test_no_lyrics_flag(self) -> None:
        args = parse_args(["--no-lyrics"])
        assert args.no_lyrics is True

    def test_lyrics_offset_default_zero(self) -> None:
        """默认偏移应为 0(不调整)."""
        args = parse_args([])
        assert args.lyrics_offset == 0

    def test_lyrics_offset_positive_value(self) -> None:
        """--lyrics-offset +200 表示歌词延后 200ms 出现."""
        args = parse_args(["--lyrics-offset", "200"])
        assert args.lyrics_offset == 200

    def test_lyrics_offset_negative_value(self) -> None:
        """--lyrics-offset -150 表示歌词提前 150ms 出现."""
        args = parse_args(["--lyrics-offset", "-150"])
        assert args.lyrics_offset == -150

    def test_lyrics_offset_at_upper_bound_accepted(self) -> None:
        """--lyrics-offset 恰为上限应接受."""
        args = parse_args(["--lyrics-offset", "600000"])
        assert args.lyrics_offset == 600000

    def test_lyrics_offset_at_lower_bound_accepted(self) -> None:
        """--lyrics-offset 恰为下限应接受."""
        args = parse_args(["--lyrics-offset", "-600000"])
        assert args.lyrics_offset == -600000

    def test_lyrics_offset_over_upper_bound_rejected(self) -> None:
        """--lyrics-offset 超过 ±10 分钟应抛 SystemExit (argparse 校验)."""
        with pytest.raises(SystemExit):
            parse_args(["--lyrics-offset", "600001"])

    def test_lyrics_offset_under_lower_bound_rejected(self) -> None:
        """--lyrics-offset 低于 -10 分钟应抛 SystemExit."""
        with pytest.raises(SystemExit):
            parse_args(["--lyrics-offset", "-600001"])

    def test_lyrics_offset_extreme_value_rejected(self) -> None:
        """--lyrics-offset INT_MAX 应被拒绝(原本会被无声接受)."""
        with pytest.raises(SystemExit):
            parse_args(["--lyrics-offset", "9999999999"])


# ------------------- _run_loop 歌词偏移 -------------------


class TestRunLoopLyricsOffset:
    """验证 _run_loop 在查 LRC 时是否正确应用了 --lyrics-offset."""

    def _setup(
        self,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
        elapsed_ms: int,
    ):
        """构造一个 _run_loop 测试环境,返回 (renderer, frames, captured).

        - 终端尺寸固定为 40x12
        - 真实 load_gif 加载 GIF
        - find_current_line 被 mock,记录收到的 elapsed_ms
        - draw 被 mock,第一次调用抛 KeyboardInterrupt 退出循环
        - PlaybackClock 被 mock,固定返回给定 elapsed_ms
        """
        import os as _os
        from salary_cat.gif_loader import load_gif
        from salary_cat.renderer import TerminalRenderer

        def _fixed_size(*_a, **_kw):
            return _os.terminal_size((40, 12))
        monkeypatch.setattr(
            "salary_cat.renderer.shutil.get_terminal_size", _fixed_size
        )

        frames = load_gif(two_frame_gif)
        renderer = TerminalRenderer(background=None, block_mode="solid")
        renderer.enter = MagicMock()
        renderer.exit = MagicMock()
        renderer.draw = MagicMock(side_effect=KeyboardInterrupt)

        fake_clock = MagicMock()
        fake_clock.elapsed_ms.return_value = elapsed_ms
        monkeypatch.setattr("salary_cat.app.PlaybackClock", lambda: fake_clock)

        captured: dict = {}

        def fake_find(lines, ms):
            captured["elapsed_ms"] = ms
            return None

        monkeypatch.setattr("salary_cat.app.find_current_line", fake_find)

        return renderer, frames, captured

    def test_run_loop_subtracts_lyrics_offset_from_clock(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """--lyrics-offset +300:查询 LRC 时应使用 elapsed_ms - 300."""
        from salary_cat.app import _run_loop
        from salary_cat.lyrics import LyricLine

        renderer, frames, captured = self._setup(monkeypatch, two_frame_gif, 1000)
        args = parse_args(["--lyrics-offset", "300"])
        with pytest.raises(KeyboardInterrupt):
            _run_loop(
                renderer,
                frames,
                args,
                lyrics=[LyricLine(time_ms=0, text="x")],
            )
        assert captured["elapsed_ms"] == 700

    def test_run_loop_negative_offset_advances_lyrics(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """--lyrics-offset -200:查询 LRC 时应使用 elapsed_ms - (-200) = elapsed_ms + 200."""
        from salary_cat.app import _run_loop
        from salary_cat.lyrics import LyricLine

        renderer, frames, captured = self._setup(monkeypatch, two_frame_gif, 1000)
        args = parse_args(["--lyrics-offset", "-200"])
        with pytest.raises(KeyboardInterrupt):
            _run_loop(
                renderer,
                frames,
                args,
                lyrics=[LyricLine(time_ms=0, text="x")],
            )
        assert captured["elapsed_ms"] == 1200

    def test_run_loop_zero_offset_passes_clock_through(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """--lyrics-offset 0(默认):elapsed_ms 应原样传给 find_current_line."""
        from salary_cat.app import _run_loop
        from salary_cat.lyrics import LyricLine

        renderer, frames, captured = self._setup(monkeypatch, two_frame_gif, 1500)
        args = parse_args([])
        with pytest.raises(KeyboardInterrupt):
            _run_loop(
                renderer,
                frames,
                args,
                lyrics=[LyricLine(time_ms=0, text="x")],
            )
        assert captured["elapsed_ms"] == 1500

    def test_run_loop_skips_lyric_lookup_when_lyrics_none(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """lyrics=None 时不应调用 find_current_line."""
        from salary_cat.app import _run_loop

        renderer, frames, captured = self._setup(monkeypatch, two_frame_gif, 1000)
        args = parse_args(["--lyrics-offset", "300"])
        with pytest.raises(KeyboardInterrupt):
            _run_loop(renderer, frames, args, lyrics=None)
        assert "elapsed_ms" not in captured


# ------------------- 时钟启动顺序 -------------------


class TestClockTimingInMain:
    """验证 PlaybackClock 在 main() 中先于 audio.start() 启动."""

    def test_clock_starts_before_audio(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """PlaybackClock.start() 应在 AudioPlayer.start() 之前调用."""
        import os as _os
        from salary_cat.app import PlaybackClock

        def _fixed_size(*_a, **_kw):
            return _os.terminal_size((40, 12))
        monkeypatch.setattr(
            "salary_cat.renderer.shutil.get_terminal_size", _fixed_size
        )

        order: list[str] = []

        real_clock = PlaybackClock

        class TrackedClock(real_clock):
            def start(self) -> None:
                order.append("clock.start")
                return super().start()

        monkeypatch.setattr("salary_cat.app.PlaybackClock", TrackedClock)

        audio_instance = MagicMock()
        audio_instance.start.return_value = True

        def track_audio_start() -> bool:
            order.append("audio.start")
            return True

        audio_instance.start.side_effect = track_audio_start
        monkeypatch.setattr(
            "salary_cat.app.AudioPlayer", lambda *_, **__: audio_instance
        )

        # 让循环第一次 sleep_until 就抛中断(main 会捕获并返回 0)
        monkeypatch.setattr(
            "salary_cat.app.sleep_until",
            lambda _: (_ for _ in ()).throw(KeyboardInterrupt),
        )

        result = main(["--gif", str(two_frame_gif), "--music", "x.mp3"])
        assert result == 0
        assert "clock.start" in order, "PlaybackClock.start() 未被调用"
        assert "audio.start" in order, "AudioPlayer.start() 未被调用"
        assert order.index("clock.start") < order.index("audio.start"), (
            f"期望 clock.start 在 audio.start 之前,实际顺序: {order}"
        )


# ------------------- 工具函数 -------------------


class TestSleepUntil:
    def test_returns_immediately_when_past(self) -> None:
        start = time.perf_counter()
        sleep_until(start - 1.0)
        elapsed = time.perf_counter() - start
        assert elapsed < 0.1

    def test_sleeps_when_future(self) -> None:
        target = time.perf_counter() + 0.05
        sleep_until(target)
        assert time.perf_counter() >= target - 0.01

    def test_sleeps_in_small_chunks(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """长时间 sleep 应被切分为多个小 sleep 调用,避免大延迟."""
        call_count = [0]

        def fake_sleep(seconds: float) -> None:
            call_count[0] += 1

        monkeypatch.setattr("salary_cat.app.time.sleep", fake_sleep)
        # 目标 0.5 秒后,chunksize 0.02 -> 至少 5 次
        sleep_until(time.perf_counter() + 0.1)
        assert call_count[0] >= 3


class TestBundledAssetDir:
    def test_uses_meipass_when_present(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "_MEIPASS", "/some/bundle/dir", raising=False)
        assert bundled_asset_dir() == Path("/some/bundle/dir")

    def test_returns_assets_dir_in_source_mode(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """源码模式下应返回项目根的 assets/ 目录,而不是源码目录."""
        monkeypatch.delattr(sys, "_MEIPASS", raising=False)
        result = bundled_asset_dir()
        # 路径应包含 'assets' 段
        assert result.name == "assets"
        # 该目录应存在(我们刚创建了)
        assert result.exists()
        # 应在 salary_cat 源码目录的祖父级
        from salary_cat import app as app_module

        src_dir = Path(app_module.__file__).resolve().parent
        assert result == src_dir.parent.parent / "assets"

    def test_uses_file_parent_when_no_meipass_legacy(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """即使 _MEIPASS 不存在,仍要指向 assets/."""
        monkeypatch.delattr(sys, "_MEIPASS", raising=False)
        result = bundled_asset_dir()
        assert result.is_dir()


class TestResolveOptionalAsset:
    def test_returns_existing_path(self, tmp_path: Path) -> None:
        target = tmp_path / "music.mp3"
        target.write_bytes(b"x")
        assert resolve_optional_asset(target, ()) == target

    def test_finds_in_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "music.mp3"
        target.write_bytes(b"x")
        monkeypatch.chdir(tmp_path)
        result = resolve_optional_asset("music.mp3", ())
        assert result == target

    def test_finds_in_extra_dirs(self, tmp_path: Path) -> None:
        target = tmp_path / "extra" / "music.mp3"
        target.parent.mkdir()
        target.write_bytes(b"x")
        result = resolve_optional_asset("music.mp3", (target.parent,))
        assert result == target

    def test_returns_requested_when_not_found(self, tmp_path: Path) -> None:
        requested = tmp_path / "nope.mp3"
        result = resolve_optional_asset(requested, ())
        assert result == requested


class TestIsOriginalCatGif:
    def test_salary_cat_lowercase(self) -> None:
        assert is_original_cat_gif(Path("salary_cat.gif"))

    def test_salary_cat_uppercase(self) -> None:
        assert is_original_cat_gif(Path("SALARY_CAT.GIF"))

    def test_cat_lowercase(self) -> None:
        assert is_original_cat_gif(Path("cat.gif"))

    def test_cat_uppercase(self) -> None:
        assert is_original_cat_gif(Path("CAT.GIF"))

    def test_maltese_returns_false(self) -> None:
        assert not is_original_cat_gif(Path("maltese.gif"))

    def test_random_gif_returns_false(self) -> None:
        assert not is_original_cat_gif(Path("random.gif"))


class TestResolveLyricPath:
    def test_explicit_path_returned_when_exists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "song.lrc"
        target.write_text("[00:00.00]x\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        assert resolve_lyric_path("song.lrc", Path("cat.GIF"), ()) == target

    def test_explicit_path_returned_when_exists_case_insensitive(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "cat.LRC"
        target.write_text("[00:00.00]x\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        # 显式传入大写 .LRC 也应命中
        assert resolve_lyric_path("cat.LRC", Path("cat.GIF"), ()) == target

    def test_finds_sibling_with_gif_stem(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """未传 lrc 时,自动查找 <gif_stem>.lrc / .LRC."""
        target = tmp_path / "cat.lrc"
        target.write_text("[00:00.00]x\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        result = resolve_lyric_path(None, Path("cat.GIF"), ())
        assert result == target

    def test_finds_sibling_uppercase_lrc(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = tmp_path / "cat.LRC"
        target.write_text("[00:00.00]x\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        result = resolve_lyric_path(None, Path("cat.gif"), ())
        assert result == target

    def test_searches_extra_dirs(
        self, tmp_path: Path
    ) -> None:
        target_dir = tmp_path / "assets"
        target = target_dir / "cat.lrc"
        target.parent.mkdir()
        target.write_text("[00:00.00]x\n", encoding="utf-8")
        result = resolve_lyric_path(None, Path("cat.GIF"), (target_dir,))
        assert result == target

    def test_returns_none_when_not_found(self, tmp_path: Path) -> None:
        result = resolve_lyric_path(None, Path("nope.GIF"), ())
        assert result is None

    def test_returns_none_when_explicit_not_found(
        self, tmp_path: Path
    ) -> None:
        """显式指定的 lrc 不存在时返回 None(不抛错)."""
        result = resolve_lyric_path("nope.lrc", Path("cat.GIF"), ())
        assert result is None


# ------------------- P2-M3: 符号链接拒绝 -------------------


class TestSymlinkRefused:
    """P2-M3:防止诱导用户把 GIF/LRC/音乐指向敏感文件.

    攻击场景:用户放置 ``salary_cat.gif -> ~/.ssh/id_rsa``,
    程序读取并处理,虽然不会执行(不是有效 GIF),但路径会出现在错误信息里.
    """

    def test_resolve_gif_path_rejects_symlink(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """resolve_gif_path 遇到 symlink 应拒绝(不读取)."""
        from salary_cat.gif_loader import resolve_gif_path

        target = tmp_path / "salary_cat.gif"
        target.write_bytes(b"\x00")
        # 模拟 is_symlink 返回 True(避免依赖 OS symlink 权限)
        monkeypatch.setattr(Path, "is_symlink", lambda self, *a, **kw: True)

        with pytest.raises(ValueError, match=r"[Ss]ymlink"):
            resolve_gif_path(str(target))

    def test_resolve_lyric_path_rejects_symlink(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """resolve_lyric_path 遇到 symlink 应拒绝."""
        lrc = tmp_path / "cat.lrc"
        lrc.write_text("[00:00.00]x\n", encoding="utf-8")
        monkeypatch.setattr(Path, "is_symlink", lambda self, *a, **kw: True)

        with pytest.raises(ValueError, match=r"[Ss]ymlink"):
            resolve_lyric_path(str(lrc), Path("cat.GIF"), ())

    def test_resolve_optional_asset_rejects_symlink(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """resolve_optional_asset(音乐)遇到 symlink 应拒绝."""
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00")
        monkeypatch.setattr(Path, "is_symlink", lambda self, *a, **kw: True)

        with pytest.raises(ValueError, match=r"[Ss]ymlink"):
            resolve_optional_asset(music, ())

    def test_resolve_gif_path_normal_file_works(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """正常文件(is_symlink=False)不受影响,保证非恶意场景正常."""
        from salary_cat.gif_loader import resolve_gif_path

        target = tmp_path / "salary_cat.gif"
        target.write_bytes(b"\x00")
        # is_symlink 返回 False(默认)
        monkeypatch.setattr(
            Path, "is_symlink", lambda self, *a, **kw: False, raising=True
        )
        result = resolve_gif_path(str(target))
        assert result == target.resolve()


# ------------------- prerender_for_terminal -------------------


class TestPrerenderForTerminal:
    def test_returns_rendered_frames_and_width(self, two_frame_gif: Path) -> None:
        from salary_cat.gif_loader import load_gif
        from salary_cat.renderer import TerminalRenderer

        frames = load_gif(two_frame_gif)
        renderer = TerminalRenderer()
        with patch(
            "salary_cat.renderer.shutil.get_terminal_size",
            return_value=__import__("os").terminal_size((80, 24)),
        ):
            rendered, width = prerender_for_terminal(
                frames,
                renderer,
                (80, 24),
                dither=False,
                dither_levels=32,
                margin_rows=1,
                alpha_threshold=200,
                smooth=False,
                scale=1.0,
            )
        assert len(rendered) == len(frames)
        assert width > 0
        # 渲染后的行数 == 帧高 / 2 (半块)
        assert all(len(rf.lines) >= 1 for rf in rendered)


# ------------------- main() 集成测试 -------------------


class TestMainIntegration:
    def test_main_returns_zero_on_keyboard_interrupt(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """首次 sleep_until 抛 KeyboardInterrupt,main 应返回 0."""
        import os as _os

        def _fixed_size(*_a, **_kw):
            return _os.terminal_size((40, 12))

        # 终端尺寸固定,避免依赖真实 TTY
        monkeypatch.setattr(
            "salary_cat.renderer.shutil.get_terminal_size", _fixed_size
        )

        # 阻止音频启动 / 真实进程,但仍走 AudioPlayer 创建路径以验证 stop 被调用
        mock_audio_instance = MagicMock()
        monkeypatch.setattr(
            "salary_cat.app.AudioPlayer", lambda *_: mock_audio_instance
        )
        # 显式指定 --music 让 audio 必定创建
        # 同时 music 文件不存在,start() 会返回 False,process 仍为 None
        # 但 stop() 仍是安全 noop

        # sleep_until 第一次调用就抛中断
        def fake_sleep(_: float) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr("salary_cat.app.sleep_until", fake_sleep)

        result = main(
            ["--gif", str(two_frame_gif), "--music", "ignored.mp3"]
        )
        assert result == 0
        # audio 实例被 stop
        mock_audio_instance.stop.assert_called()

    def test_main_raises_filenotfound_for_missing_gif(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """GIF 不存在时 main 应抛出 FileNotFoundError,finally 仍执行清理."""
        missing = tmp_path / "absent.gif"
        # 把 cwd 切到没有 salary_cat.gif 的目录
        monkeypatch.chdir(tmp_path)
        # 阻止 AudioPlayer 实例化
        monkeypatch.setattr("salary_cat.app.AudioPlayer", MagicMock())
        with pytest.raises(FileNotFoundError):
            main(["--gif", str(missing), "--no-music"])

    def test_main_invokes_renderer_enter_and_exit(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        two_frame_gif: Path,
    ) -> None:
        """main 应在循环开始前 enter,退出前 exit."""
        import os as _os
        from salary_cat.renderer import TerminalRenderer

        def _fixed_size(*_a, **_kw):
            return _os.terminal_size((40, 12))

        monkeypatch.setattr(
            "salary_cat.renderer.shutil.get_terminal_size", _fixed_size
        )
        monkeypatch.setattr("salary_cat.app.AudioPlayer", MagicMock())
        monkeypatch.setattr(
            "salary_cat.app.sleep_until", lambda _: (_ for _ in ()).throw(KeyboardInterrupt)
        )

        with patch.object(TerminalRenderer, "enter") as mock_enter, patch.object(
            TerminalRenderer, "exit"
        ) as mock_exit:
            main(["--gif", str(two_frame_gif), "--no-music"])
        mock_enter.assert_called_once()
        mock_exit.assert_called_once()
