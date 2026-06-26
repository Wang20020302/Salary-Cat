"""playback_clock 模块的测试 - 覆盖时间追踪、重置、未启动状态."""
from __future__ import annotations

import time

from salary_cat.playback_clock import PlaybackClock


class TestPlaybackClock:
    def test_elapsed_ms_zero_before_start(self) -> None:
        clock = PlaybackClock()
        assert clock.elapsed_ms() == 0

    def test_is_running_false_before_start(self) -> None:
        clock = PlaybackClock()
        assert clock.is_running() is False

    def test_is_running_true_after_start(self) -> None:
        clock = PlaybackClock()
        clock.start()
        assert clock.is_running() is True

    def test_elapsed_ms_increases_after_start(self) -> None:
        clock = PlaybackClock()
        clock.start()
        time.sleep(0.05)
        elapsed = clock.elapsed_ms()
        # 至少过了 40ms(留 10ms 误差)
        assert elapsed >= 40

    def test_reset_restarts_counting(self) -> None:
        clock = PlaybackClock()
        clock.start()
        time.sleep(0.1)
        clock.reset()
        # reset 后应从 0 附近开始
        elapsed = clock.elapsed_ms()
        assert elapsed < 50

    def test_start_can_be_called_twice(self) -> None:
        """重复 start 等同于 reset."""
        clock = PlaybackClock()
        clock.start()
        time.sleep(0.05)
        clock.start()
        elapsed = clock.elapsed_ms()
        assert elapsed < 50

    def test_elapsed_returns_int(self) -> None:
        clock = PlaybackClock()
        clock.start()
        assert isinstance(clock.elapsed_ms(), int)
