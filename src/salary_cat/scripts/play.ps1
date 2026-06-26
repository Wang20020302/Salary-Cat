# 月薪喵 - Windows MP3 播放脚本
# 通过 PowerShell -File 调用,音频路径作为 -Path 参数传入(由 Python 端用
# subprocess.Popen 列表形式传递),避免把路径拼接到 -Command 字符串,
# 彻底消除 PowerShell 语句分裂/转义绕过等命令注入面。

param(
    [Parameter(Mandatory = $true)]
    [string]$Path
)

Add-Type -AssemblyName PresentationCore

$player = New-Object System.Windows.Media.MediaPlayer
$player.Open((New-Object System.Uri($Path)))
$player.Play()

# 等待 MediaPlayer 报告音频时长,然后阻塞相同时间
while (-not $player.NaturalDuration.HasTimeSpan) {
    Start-Sleep -Milliseconds 50
}
Start-Sleep -Milliseconds (
    [int][Math]::Ceiling($player.NaturalDuration.TimeSpan.TotalMilliseconds)
)
