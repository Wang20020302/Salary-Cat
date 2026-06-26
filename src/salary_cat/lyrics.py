"""LRC 歌词文件解析与时间匹配."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# 匹配 LRC 时间标签:[mm:ss.xx] 或 [mm:ss]
_TIMESTAMP_RE = re.compile(r"\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
# 仅含元数据(无歌词内容)的行,如 [ar:歌手], [ti:歌名], [al:专辑]
_METADATA_RE = re.compile(r"^\[[a-zA-Z]+:")

# LRC 文件字节上限(防 DoS / 内存耗尽)
# 1MB 远大于任何实际 LRC(典型歌曲 LRC < 50KB)
MAX_LRC_BYTES = 1 * 1024 * 1024


@dataclass(frozen=True)
class LyricLine:
    """单行歌词,带起始时间戳(毫秒)."""

    time_ms: int
    text: str


def _parse_timestamp(match: re.Match[str]) -> int:
    """把正则匹配转换为毫秒."""
    minutes = int(match.group(1))
    seconds = int(match.group(2))
    fraction_str = match.group(3)
    if fraction_str is None:
        fraction_ms = 0
    else:
        # 补齐到 3 位,1 位 = 100ms,2 位 = 10ms,3 位 = 1ms
        fraction_ms = int(fraction_str.ljust(3, "0"))
    return minutes * 60_000 + seconds * 1000 + fraction_ms


def parse_lrc(path: str | Path) -> list[LyricLine]:
    """解析 LRC 文件,返回按时间升序排列的歌词行列表.

    支持:
    - 单行多时间标签:[00:00.00][00:10.00]重复句
    - 元数据行(以 [xx:...] 形式)被忽略
    - 无法解析的行被忽略
    - 文本自动 strip

    安全:
    - 文件大小 ≤ :data:`MAX_LRC_BYTES`,超限抛 :class:`ValueError`
    - 直接 ``stat + read`` 不预检 ``exists()``,消除 TOCTOU 窗口
    """
    lrc_path = Path(path)
    # 先 stat(失败抛 FileNotFoundError,既不泄漏路径也不竞态)
    try:
        size = lrc_path.stat().st_size
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"LRC file not found: {lrc_path}") from exc
    if size > MAX_LRC_BYTES:
        raise ValueError(
            f"LRC too large: {size:,} bytes (max {MAX_LRC_BYTES:,})"
        )
    # 直接读;缺失文件抛 FileNotFoundError(覆盖 stat 与 read 之间的竞态)
    raw = lrc_path.read_text(encoding="utf-8")
    lines: list[LyricLine] = []
    for raw_line in raw.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _METADATA_RE.match(stripped):
            continue
        timestamps = _TIMESTAMP_RE.findall(stripped)
        if not timestamps:
            continue
        # 去掉所有时间标签,剩余就是歌词文本
        text = _TIMESTAMP_RE.sub("", stripped).strip()
        for ts_match in _TIMESTAMP_RE.finditer(stripped):
            ms = _parse_timestamp(ts_match)
            lines.append(LyricLine(time_ms=ms, text=text))
    lines.sort(key=lambda line: line.time_ms)
    return lines


def find_current_line(
    lines: list[LyricLine], elapsed_ms: int
) -> LyricLine | None:
    """根据已播放毫秒数,返回当前应显示的歌词行.

    - 早于第一行:返回 None
    - 在两行之间:返回较早的那行
    - 超过最后一行:固定返回最后一行(让用户看到结束语)
    """
    if not lines or elapsed_ms < lines[0].time_ms:
        return None
    current: LyricLine | None = None
    for line in lines:
        if line.time_ms <= elapsed_ms:
            current = line
        else:
            break
    return current
