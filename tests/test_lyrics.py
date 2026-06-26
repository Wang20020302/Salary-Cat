"""lyrics 模块的测试 - 覆盖 LRC 解析、时间匹配、边界 case."""
from __future__ import annotations

from pathlib import Path

import pytest

from salary_cat.lyrics import LyricLine, find_current_line, parse_lrc


class TestParseLrc:
    def test_parse_simple_returns_three_lines(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        assert len(lines) == 3

    def test_parse_simple_returns_lyricline_instances(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        assert all(isinstance(l, LyricLine) for l in lines)

    def test_parse_simple_first_line_timestamps(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        assert lines[0].time_ms == 0
        assert lines[0].text == "月薪喵"

    def test_parse_simple_second_line_timestamps(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        assert lines[1].time_ms == 2000  # 00:02.00 = 2 秒 = 2000ms
        assert lines[1].text == "我真的特别爱你"

    def test_parse_simple_third_line_timestamps(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        assert lines[2].time_ms == 4000
        assert lines[2].text == "小猫陪我到天明"

    def test_parse_sorted_by_time(self, tmp_path: Path) -> None:
        """即使文件中时间戳乱序,返回结果也应按时间升序."""
        path = tmp_path / "unordered.lrc"
        path.write_text(
            "[00:10.00]第三行\n"
            "[00:00.00]第一行\n"
            "[00:05.00]第二行\n",
            encoding="utf-8",
        )
        lines = parse_lrc(path)
        assert [l.text for l in lines] == ["第一行", "第二行", "第三行"]

    def test_parse_handles_multi_timestamp(self, multi_timestamp_lrc: Path) -> None:
        """[00:00.00][00:10.00]应展开为两条独立行,文本相同."""
        lines = parse_lrc(multi_timestamp_lrc)
        # [00:00] 重复句, [00:03] 第二行, [00:10] 重复句 -> 3 条
        assert len(lines) == 3
        assert lines[0].text == "重复句"
        assert lines[0].time_ms == 0
        assert lines[1].text == "第二行"
        assert lines[1].time_ms == 3000
        assert lines[2].text == "重复句"
        assert lines[2].time_ms == 10000

    def test_parse_skips_metadata_and_invalid(self, malformed_lrc: Path) -> None:
        """元数据 [ar:...] 和无效行应被忽略,只保留有效时间标签行."""
        lines = parse_lrc(malformed_lrc)
        texts = [l.text for l in lines]
        assert "有效歌词" in texts
        assert "另一行" in texts
        # 元数据和无效行不应产生 LyricLine
        assert len(lines) == 2

    def test_parse_empty_file_returns_empty_list(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.lrc"
        path.write_text("", encoding="utf-8")
        assert parse_lrc(path) == []

    def test_parse_file_with_no_lyrics_returns_empty(self, tmp_path: Path) -> None:
        path = tmp_path / "no_lyrics.lrc"
        path.write_text(
            "# 只有注释\n[ar:佚名]\n[ti:无标题]\n",
            encoding="utf-8",
        )
        assert parse_lrc(path) == []

    def test_parse_handles_centiseconds(self, tmp_path: Path) -> None:
        """[00:01.50] = 1.5 秒 = 1500ms."""
        path = tmp_path / "cs.lrc"
        path.write_text("[00:01.50]行一\n", encoding="utf-8")
        lines = parse_lrc(path)
        assert lines[0].time_ms == 1500

    def test_parse_handles_minutes_over_10(self, tmp_path: Path) -> None:
        """[12:34.56] = 12*60 + 34.56 秒 = 754560ms."""
        path = tmp_path / "long.lrc"
        path.write_text("[12:34.56]行一\n", encoding="utf-8")
        lines = parse_lrc(path)
        assert lines[0].time_ms == 754560

    def test_parse_preserves_empty_text(self, tmp_path: Path) -> None:
        """[00:00.00] 允许文本为空(可能用作停顿标记)."""
        path = tmp_path / "empty_line.lrc"
        path.write_text("[00:00.00]\n[00:01.00]行一\n", encoding="utf-8")
        lines = parse_lrc(path)
        assert len(lines) == 2
        assert lines[0].text == ""
        assert lines[1].text == "行一"

    def test_parse_strips_whitespace(self, tmp_path: Path) -> None:
        """歌词文本应去除首尾空白."""
        path = tmp_path / "ws.lrc"
        path.write_text("[00:00.00]  带空格歌词  \n", encoding="utf-8")
        lines = parse_lrc(path)
        assert lines[0].text == "带空格歌词"

    def test_parse_raises_filenotfound(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            parse_lrc(tmp_path / "nope.lrc")


class TestFindCurrentLine:
    def test_returns_none_before_first_line(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        # 第一行 0ms 之前,elapsed < 0 不可能;但 elapsed=0 之前(假设)
        # 因为第一行就是 0ms,所以 elapsed=0 应当返回第一行
        # 测试 elapsed < 0 的情况
        result = find_current_line(lines, -100)
        assert result is None

    def test_returns_first_line_at_zero(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        result = find_current_line(lines, 0)
        assert result is not None
        assert result.text == "月薪喵"

    def test_returns_first_line_before_second(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        result = find_current_line(lines, 1500)  # 0~2s
        assert result is not None
        assert result.text == "月薪喵"

    def test_returns_second_line_at_2s(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        result = find_current_line(lines, 2000)
        assert result is not None
        assert result.text == "我真的特别爱你"

    def test_returns_third_line_at_4s(self, simple_lrc: Path) -> None:
        lines = parse_lrc(simple_lrc)
        result = find_current_line(lines, 4000)
        assert result is not None
        assert result.text == "小猫陪我到天明"

    def test_returns_last_line_after_end(self, simple_lrc: Path) -> None:
        """超过最后一行时间后,应继续显示最后一行."""
        lines = parse_lrc(simple_lrc)
        result = find_current_line(lines, 99999)
        assert result is not None
        assert result.text == "小猫陪我到天明"

    def test_returns_none_for_empty_list(self) -> None:
        assert find_current_line([], 0) is None

    def test_returns_none_for_empty_list_any_time(self) -> None:
        assert find_current_line([], 9999) is None


# ------------------- P1-M2: LRC 字节上限 + P3-L1: TOCTOU -------------------


class TestParseLrcLimits:
    """防止恶意/超大 LRC 文件耗尽内存;修复 exists() 预检 TOCTOU."""

    def test_oversize_lrc_rejected(self, tmp_path: Path) -> None:
        """文件超过 MAX_LRC_BYTES 应抛 ValueError."""
        from salary_cat.lyrics import MAX_LRC_BYTES

        large = tmp_path / "huge.lrc"
        # 写一行就超限的内容
        large.write_bytes(b"[00:00.00]" + b"x" * (MAX_LRC_BYTES + 1))

        with pytest.raises(ValueError, match="too large"):
            parse_lrc(large)

    def test_at_byte_limit_accepted(self, tmp_path: Path) -> None:
        """字节数恰为上限时应接受(边界)."""
        from salary_cat.lyrics import MAX_LRC_BYTES

        # 构造一个最大尺寸的有效 LRC:行长度 = MAX_LRC_BYTES,时间标签占 10 字节
        at_limit = tmp_path / "at_limit.lrc"
        content = b"[00:00.00]" + b"x" * (MAX_LRC_BYTES - 10)
        # 校验构造总长 == MAX_LRC_BYTES
        assert len(content) == MAX_LRC_BYTES
        at_limit.write_bytes(content)

        lines = parse_lrc(at_limit)
        assert lines[0].text.startswith("x")  # 内容被正确读出

    def test_missing_file_raises_without_exists_check(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """P3-L1: 修复 TOCTOU — 移除 exists() 预检,直接用 try/except 读文件.

        验证:即使 monkeypatch 掉 exists() 让它返回 True(模拟竞态),
        读不到的缺失文件也应抛 FileNotFoundError。
        """
        from pathlib import Path as _P

        missing = tmp_path / "never_exists.lrc"
        assert not missing.exists()

        # 模拟"exists 报 True 但 read 失败"的竞态条件
        monkeypatch.setattr(
            _P, "exists", lambda self, *a, **kw: True, raising=True
        )

        with pytest.raises(FileNotFoundError):
            parse_lrc(missing)

    def test_max_lrc_bytes_is_reasonable(self) -> None:
        """MAX_LRC_BYTES 默认值应 >= 64KB(允许大型多语种 LRC)且 <= 16MB."""
        from salary_cat.lyrics import MAX_LRC_BYTES

        assert 64 * 1024 <= MAX_LRC_BYTES <= 16 * 1024 * 1024

