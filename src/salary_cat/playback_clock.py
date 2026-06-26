"""播放时间追踪 - 基于 perf_counter 推算当前播放位置.

我们不解析 MP3 帧来获取精确播放时长,而是依赖主循环的稳定帧率
近似估算。这对于歌词同步来说足够(LRC 精度通常只到 0.01s)。
"""
from __future__ import annotations

import time


class PlaybackClock:
    """单调递增的播放时间追踪器,支持启动、重置."""

    def __init__(self) -> None:
        self._start: float | None = None

    def start(self) -> None:
        """开始/重新开始计时."""
        self._start = time.perf_counter()

    def reset(self) -> None:
        """重置为零(语义同 start)."""
        self._start = time.perf_counter()

    def is_running(self) -> bool:
        """是否已启动."""
        return self._start is not None

    def elapsed_ms(self) -> int:
        """已播放毫秒数,未启动时返回 0."""
        if self._start is None:
            return 0
        return int((time.perf_counter() - self._start) * 1000)
