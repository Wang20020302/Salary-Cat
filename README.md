# 月薪喵 (Salary Cat) 🐱

> 在你的终端里养一只月薪喵 GIF 表情包。

参考自 [Einswen/SalaryCat](https://github.com/Einswen/SalaryCat),月薪喵以 ANSI TrueColor 半块字符在终端中循环播放,可选 mp3 背景音乐、实时 FPS 显示和多角色切换。

## 特性

- 🎨 **ANSI TrueColor 渲染** — 24-bit 真彩色,默认实心方块,可选半块字符
- 📐 **自适应缩放** — 跟随终端尺寸自动重排,边距与居中可调
- 🔊 **跨平台音频** — macOS `afplay` / Windows PowerShell MediaPlayer / Linux `ffplay`/`mpv`/`mpg123`/`cvlc`/`play`
- 🎤 **LRC 歌词同步** — 自动发现与 GIF 同名的 `.lrc` 文件,实时显示并替换页脚文字
- 🐾 **多角色支持** — 通过 `--gif` 切换任何 GIF
- 📊 **实时 FPS** — `--fps` 显示真实帧率
- ⌨️ **优雅退出** — Ctrl+C 安全恢复光标与屏幕

## 安装

```bash
# 克隆 / 解压项目
cd 月薪喵

# 创建虚拟环境(推荐)
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate    # macOS / Linux

# 安装为可编辑包
pip install -e .
```

> Python 3.10+ 与 Pillow 是唯一外部运行时依赖。

## 准备资源

把月薪喵表情包放到 `assets/` 目录:

```
assets/
├── salary_cat.gif    # 默认动画(必需)
├── music.mp3         # 背景音乐(可选)
└── salary_cat.lrc    # 歌词文件(可选,与 GIF 同名)
```

文件名大小写不敏感,`salary_cat.GIF` / `SALARY_CAT.GIF` 都会被识别。也可以用 `--gif` 指向任意路径。

> 💡 歌词文件 **默认与 GIF 同名**(如 GIF 是 `cat.GIF` 就找 `cat.lrc`),搜索顺序:当前目录 → `assets/` → GIF 所在目录。需要手动指定时可用 `--lrc path/to/foo.lrc`。

## 使用

```bash
# 最简方式
salary-cat

# 或
python -m salary_cat
```

### 命令行选项

| 选项 | 说明 | 默认值 |
|------|------|--------|
| `--gif PATH` | GIF 路径(支持别名) | `salary_cat.gif` |
| `--fps` | 显示实时 FPS | 关闭 |
| `--dither` | 启用 Floyd-Steinberg 抖动 | 关闭 |
| `--dither-levels N` | 抖动量化的颜色级数 (2-256) | 32 |
| `--margin-rows N` | 图像上下空白行数 | 1 |
| `--scale F` | 缩放因子 0.1-1.0 | 1.0 |
| `--no-trim` | 保留透明边不裁剪 | 裁剪 |
| `--alpha-threshold N` | 透明像素阈值 0-255 | 200 |
| `--half-block` | 高分辨率半块模式 | 关闭(实心块) |
| `--smooth` | 抗锯齿缩放 | 关闭(锐利像素) |
| `--music PATH` | 自定义 mp3 路径 | `music.mp3`(仅默认角色) |
| `--no-music` | 关闭音频 | 关闭 |
| `--lrc PATH` | 自定义 LRC 歌词文件 | 与 GIF 同名的 `<stem>.lrc` |
| `--no-lyrics` | 关闭歌词显示 | 关闭 |
| `--lyrics-offset MS` | 歌词同步微调(毫秒,可正可负) | `0` |
| `--message TEXT` | 自定义页脚文字 | 我真的特别爱你 月薪喵 |
| `--no-message` | 隐藏页脚 | 关闭 |

### 多角色示例

```bash
# 切换为参考项目中的马尔济斯小狗
salary-cat --gif maltese.gif

# 缩放为 0.5 倍 + 显示 FPS
salary-cat --scale 0.5 --fps

# 半块模式 + 自定义消息
salary-cat --half-block --message "你好世界"

# 无音乐、无页脚的极简模式
salary-cat --no-music --no-message

# 手动指定歌词文件(覆盖自动发现)
salary-cat --lrc ./lyrics/song.lrc

# 屏蔽歌词,只保留页脚
salary-cat --no-lyrics

# 歌词比音频快 200ms,需要延后显示
salary-cat --lyrics-offset 200

# 歌词比音频慢 150ms,需要提前显示
salary-cat --lyrics-offset -150
```

按 **Ctrl+C** 即可退出,光标与终端状态会安全恢复。

## 歌词(LRC)功能

把 `.lrc` 文件放在与 GIF **同名**(仅后缀不同)的位置,启动时会被自动加载并按播放时间同步显示在页脚位置 —— 也就是说,歌词会 **替换** 默认的页脚文字,而不是叠加显示。

### 文件位置与命名

- 默认查找顺序:**当前目录** → `assets/` → **GIF 所在目录**
- 命名规则:`<gif 主名>.lrc` 或 `<gif 主名>.LRC`,文件名大小写不敏感
- 示例:GIF 是 `cat.GIF`,歌词就命名为 `cat.lrc`
- 想指向其他位置时,用 `--lrc path/to/foo.lrc` 显式传入

### LRC 格式

标准 LRC 歌词格式,每行一个时间标签 + 歌词文本:

```lrc
[ti:月薪喵]
[ar:月薪喵]
[00:00.00]我真的特别爱你
[00:02.50]月薪喵 月薪喵
[00:05.00]小猫陪我到天明
[00:07.50]永远不分离
[00:10.00]月薪喵
```

支持的特性:

- **元数据行**(以 `[xx:...]` 开头,如 `[ti:]` `[ar:]` `[al:]`)会被忽略
- **多时间标签**:`[00:00.00][00:30.00]重复句` —— 同一句歌词在两个时刻各显示一次
- **任意精度**:`[00:01.5]` / `[00:01.50]` / `[00:01.500]` 都能识别(分别代表 500ms / 50ms / 1ms 精度)
- **跨分钟**:`[03:25.75]` 正常解析
- 时间以 `time.perf_counter()` 为基准,启动后即开始计时,与音频播放解耦(允许静音播放歌词)

### 显示规则

- 启动时间早于第一行歌词 → 显示页脚
- 进入某行歌词的时间区间 → 歌词 **替换** 页脚文字
- 超过最后一行 → 固定显示最后一句
- 使用 `--no-lyrics` → 始终显示页脚(或 `--message` 自定义文字)

### 同步微调(`--lyrics-offset`)

LRC 文件通常是按音频 t=0 编写的,但由于音频子进程启动延迟、终端渲染耗时等,实际播放与时钟之间可能存在几十~几百毫秒的偏差。使用 `--lyrics-offset MS` 可以微调:

- **正数**:歌词 **延后** 出现(在 LRC 中向前查更早一行),适用于歌词比音频 **快** 的情况
- **负数**:歌词 **提前** 出现(在 LRC 中向后查更晚一行),适用于歌词比音频 **慢** 的情况
- **单位**:毫秒

```bash
# 歌词比音频快 200ms,延后 200ms 显示
salary-cat --lyrics-offset 200

# 歌词比音频慢 150ms,提前 150ms 显示
salary-cat --lyrics-offset -150
```

> 💡 月薪喵默认会让 `PlaybackClock` 在 `AudioPlayer.start()` **之前**启动,所以在大多数情况下不调偏移就能对齐;只有当 LRC 是按第三方播放器的时间轴编写、或音频有显著预热延迟时,才需要 `--lyrics-offset`。

## 开发

### 测试

```bash
pip install -e .[test]
pytest
```

测试套件遵循 TDD(红-绿-重构),所有 189 个测试覆盖:

- `tests/test_gif_loader.py` — GIF 加载、抖动、裁剪、缩放适配 (35 测试)
- `tests/test_renderer.py` — ANSI 编码、屏幕合成、差分渲染、CJK 宽度、歌词占位 (48 测试)
- `tests/test_audio_player.py` — 跨平台后端探测与进程管理 (22 测试)
- `tests/test_lyrics.py` — LRC 解析、多时间标签、元数据跳过、时间匹配 (23 测试)
- `tests/test_playback_clock.py` — 基于 `time.perf_counter()` 的播放时钟 (7 测试)
- `tests/test_app.py` — CLI 解析、主循环、终端尺寸监听、歌词加载、歌词偏移、时钟/音频启动顺序、优雅退出 (54 测试)

### 覆盖率

```bash
pytest --cov=src/salary_cat --cov-report=term-missing
```

## 打包为独立可执行文件

```bash
pip install -e .[build]
pyinstaller --onefile --name salary-cat ^
    --add-data "src/salary_cat/app.py;salary_cat" ^
    src/salary_cat/__main__.py
```

## 项目结构

```
月薪喵/
├── pyproject.toml             # 项目配置 + 依赖
├── .gitignore
├── README.md
├── src/
│   └── salary_cat/
│       ├── __init__.py
│       ├── __main__.py        # python -m 入口
│       ├── app.py             # CLI + 主循环
│       ├── gif_loader.py      # GIF 加载/缩放/抖动
│       ├── renderer.py        # ANSI 终端渲染
│       ├── audio_player.py    # 跨平台音频
│       ├── lyrics.py          # LRC 解析与时间匹配
│       └── playback_clock.py  # 基于 perf_counter 的播放时钟
└── tests/
    ├── conftest.py            # 共享 fixtures(动态生成最小 GIF / LRC)
    ├── test_gif_loader.py
    ├── test_renderer.py
    ├── test_audio_player.py
    ├── test_lyrics.py
    ├── test_playback_clock.py
    └── test_app.py
```

## 兼容性

- **Python**: 3.10+
- **终端**: Windows Terminal / iTerm2 / 任何支持 ANSI TrueColor 的现代终端
- **平台**: Windows / macOS / Linux

Windows 7 及以下的旧 `cmd.exe` 不支持 ANSI 转义码,请使用 Windows Terminal 或 PowerShell 7+。

## 致谢

- 参考项目: [Einswen/SalaryCat](https://github.com/Einswen/SalaryCat)
- Python 图像处理: [Pillow](https://python-pillow.org/)

## 许可证

Apache License 2.0
