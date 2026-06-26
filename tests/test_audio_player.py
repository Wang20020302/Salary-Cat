"""audio_player 模块的测试 - 覆盖跨平台音频后端探测与进程管理."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from salary_cat.audio_player import AudioPlayer


# ------------------- 路径与文件存在 -------------------


class TestAudioPlayerFilePresence:
    def test_init_accepts_string_path(self, tmp_path: Path) -> None:
        p = AudioPlayer(str(tmp_path / "music.mp3"))
        assert p.path == tmp_path / "music.mp3"

    def test_init_accepts_path_object(self, tmp_path: Path) -> None:
        p = AudioPlayer(tmp_path / "music.mp3")
        assert p.path == tmp_path / "music.mp3"

    def test_init_process_is_none(self, tmp_path: Path) -> None:
        p = AudioPlayer(tmp_path / "music.mp3")
        assert p.process is None

    def test_start_returns_false_when_file_missing(self, tmp_path: Path) -> None:
        p = AudioPlayer(tmp_path / "nope.mp3")
        assert p.start() is False

    def test_start_does_not_set_process_when_file_missing(self, tmp_path: Path) -> None:
        p = AudioPlayer(tmp_path / "nope.mp3")
        p.start()
        assert p.process is None


# ------------------- 后端命令选择 -------------------


def _which_map(mapping: dict[str, str | None]) -> callable:
    """构造 shutil.which 的替代函数,按 executable 名称返回路径或 None."""

    def _which(name: str) -> str | None:
        return mapping.get(name)

    return _which


class TestCommandDarwin:
    def test_darwin_uses_afplay(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Darwin"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"afplay": "/usr/bin/afplay"}),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "afplay"
        assert str(music.resolve()) in cmd


class TestCommandWindows:
    def test_windows_uses_powershell_file_mode(self, tmp_path: Path) -> None:
        """Windows 后端必须用 -File 调用脚本,而不是 -Command 拼接字符串(防命令注入)."""
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"powershell": "C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"}),
        ):
            cmd = p._command()
        assert cmd is not None
        assert "powershell" in cmd[0].lower()
        # 安全标记:必须用 -File + 独立 -Path 参数
        assert "-File" in cmd
        assert "-Path" in cmd
        # 不应再用 -Command 模式(那是注入面)
        assert "-Command" not in cmd
        # 脚本路径应在 -File 之后
        script_index = cmd.index("-File")
        assert cmd[script_index + 1].endswith(".ps1")
        # 音频路径应在 -Path 之后,作为独立 list 元素(不被插值)
        path_index = cmd.index("-Path")
        assert cmd[path_index + 1] == str(music.resolve())
        # 命令中任意位置都不应包含 PowerShell 插值串
        joined = "\n".join(cmd)
        assert "$path" not in joined
        assert "Add-Type" not in joined

    def test_windows_path_with_newline_passed_safely(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """音频路径含换行符时仍作为独立参数,不会被 PS 当作语句分隔符.

        这是 H1 报告的核心场景:在 -Command 模式下,'evil\\ncalc\\n' 会被 PowerShell
        语句分裂注入任意命令;在 -File + 参数模式下,整个字符串作为 $Path 绑定。
        """
        # 模拟一个含换行符的路径(不实际创建文件;我们只测 _command 构造)
        music = tmp_path / "evil\ncalc\n.mp3"
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"powershell": "C:/PS/powershell.exe"}),
        ):
            cmd = p._command()
        assert cmd is not None
        # 整个含换行符的路径必须作为单一 list 元素存在
        path_args = [arg for arg in cmd if "\ncalc" in arg]
        assert len(path_args) == 1, (
            f"含换行符的路径必须是单一独立参数,实际 list: {cmd!r}"
        )
        # 任何元素都不应被 'calc' 单独提出来(那意味着语句分裂)
        assert "calc\n.mp3" not in cmd
        assert "calc" not in [a.strip() for a in cmd]
        # 不应使用 -Command
        assert "-Command" not in cmd

    def test_windows_path_with_quote_passed_safely(self, tmp_path: Path) -> None:
        """音频路径含单引号/双引号时也安全(不依赖 shell/PowerShell 转义)."""
        music = tmp_path / "it's a 'song'.mp3"
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"powershell": "C:/PS/powershell.exe"}),
        ):
            cmd = p._command()
        assert cmd is not None
        # 整个路径作为一个独立参数
        path_index = cmd.index("-Path")
        assert cmd[path_index + 1] == str(music.resolve())
        assert cmd[path_index + 1].count("'") >= 2  # 路径里的引号原样保留
        # 不应使用 -Command(那是字符串拼接,需要手动转义引号)
        assert "-Command" not in cmd

    def test_windows_falls_back_to_pwsh(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {"powershell": None, "pwsh": "C:/Program Files/PowerShell/7/pwsh.exe"}
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert "pwsh" in cmd[0].lower()
        assert "-File" in cmd

    def test_windows_returns_none_when_powershell_missing(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which", side_effect=_which_map({})
        ):
            cmd = p._command()
        assert cmd is None

    def test_windows_returns_none_when_script_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """当 _ps_script_path() 指向不存在的脚本时,应安全降级(无音频),不抛错."""
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        # 让 _ps_script_path() 返回一个不存在的路径
        from salary_cat.audio_player import _ps_script_path

        monkeypatch.setattr(
            "salary_cat.audio_player._ps_script_path",
            lambda: tmp_path / "nonexistent.ps1",
        )
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"powershell": "C:/PS/powershell.exe"}),
        ):
            cmd = p._command()
        assert cmd is None


class TestPsScriptAsset:
    """验证 PowerShell 播放脚本随包发布."""

    def test_ps_script_path_returns_existing_file(self) -> None:
        from salary_cat.audio_player import _ps_script_path

        script = _ps_script_path()
        assert script.exists(), f"PS 脚本不存在: {script}"
        assert script.suffix == ".ps1"

    def test_ps_script_declares_param_for_path(self) -> None:
        """脚本应通过 param() 声明 $Path 参数,避免从字符串解析."""
        from salary_cat.audio_player import _ps_script_path

        content = _ps_script_path().read_text(encoding="utf-8")
        assert "param(" in content
        assert "$Path" in content

    def test_ps_script_uses_media_player(self) -> None:
        """脚本必须实际调用 MediaPlayer 才能完成播放."""
        from salary_cat.audio_player import _ps_script_path

        content = _ps_script_path().read_text(encoding="utf-8")
        assert "MediaPlayer" in content
        assert ".Play()" in content

    def test_ps_script_path_uses_meipass_when_present(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """PyInstaller 打包后,_MEIPASS 应优先."""
        import sys as _sys

        fake_meipass = "/__fake_meipass__"
        with monkeypatch.context() as m:
            m.setattr(_sys, "_MEIPASS", fake_meipass, raising=False)
            from salary_cat.audio_player import _ps_script_path

            result = _ps_script_path()
        # as_posix() 跨平台统一用 / 分隔,避免 Windows 下 \\ 转换造成误判
        assert result.as_posix().startswith(fake_meipass)
        assert result.name == "play.ps1"


class TestCommandLinux:
    def test_linux_prefers_ffplay(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {"ffplay": "/usr/bin/ffplay", "mpv": "/usr/bin/mpv"}
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "ffplay"

    def test_linux_falls_back_to_mpv(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {"ffplay": None, "mpv": "/usr/bin/mpv", "mpg123": "/usr/bin/mpg123"}
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "mpv"

    def test_linux_falls_back_to_mpg123(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {"ffplay": None, "mpv": None, "mpg123": "/usr/bin/mpg123"}
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "mpg123"

    def test_linux_falls_back_to_cvlc(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {
                    "ffplay": None,
                    "mpv": None,
                    "mpg123": None,
                    "cvlc": "/usr/bin/cvlc",
                }
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "cvlc"

    def test_linux_falls_back_to_play(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map(
                {
                    "ffplay": None,
                    "mpv": None,
                    "mpg123": None,
                    "cvlc": None,
                    "play": "/usr/bin/play",
                }
            ),
        ):
            cmd = p._command()
        assert cmd is not None
        assert cmd[0] == "play"

    def test_linux_returns_none_without_any_player(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which", side_effect=_which_map({})
        ):
            cmd = p._command()
        assert cmd is None


# ------------------- 启动与停止 -------------------


class TestAudioPlayerStart:
    def test_start_returns_false_when_no_backend(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        with patch("salary_cat.audio_player.platform.system", return_value="Linux"), patch(
            "salary_cat.audio_player.shutil.which", side_effect=_which_map({})
        ):
            assert p.start() is False
        assert p.process is None

    def test_start_invokes_popen_with_correct_command(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        mock_proc = MagicMock()
        with patch("salary_cat.audio_player.platform.system", return_value="Darwin"), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"afplay": "/usr/bin/afplay"}),
        ), patch("salary_cat.audio_player.subprocess.Popen", return_value=mock_proc) as mock_popen:
            result = p.start()
        assert result is True
        # 验证 Popen 用 stdin=DEVNULL 等参数
        call = mock_popen.call_args
        assert call.args[0][0] == "afplay"
        assert call.kwargs["stdin"] == subprocess.DEVNULL
        assert call.kwargs["stdout"] == subprocess.DEVNULL
        assert call.kwargs["stderr"] == subprocess.DEVNULL
        # process 属性应被设置
        assert p.process is mock_proc

    def test_start_on_windows_uses_creationflags(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        mock_proc = MagicMock()
        with patch("salary_cat.audio_player.platform.system", return_value="Windows"), patch(
            "salary_cat.audio_player.os.name", "nt"
        ), patch(
            "salary_cat.audio_player.shutil.which",
            side_effect=_which_map({"powershell": "C:/PS/powershell.exe"}),
        ), patch("salary_cat.audio_player.subprocess.Popen", return_value=mock_proc) as mock_popen:
            with patch("salary_cat.audio_player.subprocess.CREATE_NEW_PROCESS_GROUP", 0x00000200):
                p.start()
        call = mock_popen.call_args
        assert call.kwargs["creationflags"] == 0x00000200


class TestAudioPlayerStop:
    def test_stop_noop_when_process_is_none(self, tmp_path: Path) -> None:
        p = AudioPlayer(tmp_path / "music.mp3")
        # 不应抛错
        p.stop()

    def test_stop_noop_when_process_already_finished(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        # 模拟已结束的进程
        mock_proc = MagicMock()
        mock_proc.poll.return_value = 0
        p.process = mock_proc
        p.stop()
        mock_proc.terminate.assert_not_called()

    def test_stop_terminates_running_process(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        mock_proc = MagicMock()
        mock_proc.poll.return_value = None  # 还在运行
        p.process = mock_proc
        p.stop()
        mock_proc.terminate.assert_called_once()
        mock_proc.wait.assert_called_once()

    def test_stop_kills_when_terminate_times_out(self, tmp_path: Path) -> None:
        music = tmp_path / "music.mp3"
        music.write_bytes(b"\x00" * 10)
        p = AudioPlayer(music)
        mock_proc = MagicMock()
        mock_proc.poll.return_value = None
        mock_proc.wait.side_effect = [
            subprocess.TimeoutExpired(cmd="x", timeout=1.0),
            None,  # kill 后的 wait
        ]
        p.process = mock_proc
        p.stop()
        mock_proc.terminate.assert_called_once()
        mock_proc.kill.assert_called_once()
