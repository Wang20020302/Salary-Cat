"""跨平台音频播放 - 探测后端并以后台进程播放 mp3."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def _ps_script_path() -> Path:
    """定位 Windows PowerShell 播放脚本.

    源码模式:``<repo>/src/salary_cat/scripts/play.ps1``
    PyInstaller frozen:``_MEIPASS/salary_cat/scripts/play.ps1``
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "salary_cat" / "scripts" / "play.ps1"
    return Path(__file__).resolve().parent / "scripts" / "play.ps1"


class AudioPlayer:
    """封装跨平台 mp3 播放,无后端时静默失败."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> bool:
        """启动播放,返回是否成功启动(文件存在 + 后端可用)."""
        if not self.path.exists():
            return False
        command = self._command()
        if command is None:
            return False
        creationflags = 0
        if os.name == "nt":
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        return True

    def stop(self) -> None:
        """优雅停止:先 terminate,1 秒后未退则 kill."""
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def _command(self) -> list[str] | None:
        """按平台探测音频后端命令,找不到返回 None.

        Windows 后端使用 ``powershell -File <script.ps1> -Path <audio>`` 模式:
        音频路径作为独立 list 元素传给 subprocess,避免嵌入 -Command 字符串,
        防止含换行符 / 引号的恶意路径触发 PowerShell 语句分裂或转义绕过。
        """
        system = platform.system()
        path = str(self.path.resolve())
        if system == "Darwin" and shutil.which("afplay"):
            return ["afplay", path]
        if system == "Windows":
            shell = shutil.which("powershell") or shutil.which("pwsh")
            script = _ps_script_path()
            if shell and script.exists():
                return [
                    shell,
                    "-NoProfile",
                    "-ExecutionPolicy", "Bypass",
                    "-File", str(script),
                    "-Path", path,
                ]
            return None
        players = [
            ("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]),
            ("mpv", ["mpv", "--no-video", "--really-quiet", path]),
            ("mpg123", ["mpg123", "-q", path]),
            ("cvlc", ["cvlc", "--play-and-exit", "--intf", "dummy", path]),
            ("play", ["play", "-q", path]),
        ]
        for executable, command in players:
            if shutil.which(executable):
                return command
        return None
