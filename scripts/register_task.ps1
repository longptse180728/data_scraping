# Đăng ký tác vụ "TrinhSat" chạy mỗi 2 giờ, không chạy chồng.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
# pythonw.exe: chạy nền không mở cửa sổ console (đóng cửa sổ console sẽ dừng lượt chạy giữa chừng)
$python = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { throw "Không thấy $python — hãy tạo .venv trước." }

$action = New-ScheduledTaskAction -Execute $python -Argument "-X utf8 -m trinhsat.run" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 2)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Hours 2) -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries

Register-ScheduledTask -TaskName "TrinhSat" -Action $action -Trigger $trigger -Settings $settings `
  -Description "Trinh Sát: cào Google Trends/News mỗi 2 giờ" -Force | Out-Null
Write-Output "Đã đăng ký tác vụ TrinhSat. Lượt đầu chạy sau 5 phút."
