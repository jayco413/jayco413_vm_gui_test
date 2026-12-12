# Runs in the Windows test VM (over SSH): runs a PowerShell script in the signed-in user's desktop session, which
# SSH sessions do not have, and prints its output. The SSH user must be the user signed in to the desktop.
#
#   run-on-desktop.ps1 -Script C:\GuiTest\x.ps1 [-Arguments '...'] [-TimeoutSeconds 300] [-NoWait]
param([Parameter(Mandatory)][string]$Script, [string]$Arguments = '', [int]$TimeoutSeconds = 300, [switch]$NoWait)
$dir = Split-Path $PSCommandPath
$id = [Guid]::NewGuid().ToString('N').Substring(0, 8)
$log = Join-Path $dir "desktop-$id.log"
$done = Join-Path $dir "desktop-$id.done"
# The command goes in a script file (schtasks cannot take nested quotes), started with a hidden window.
$wrapper = Join-Path $dir "desktop-$id.ps1"
Set-Content -Path $wrapper -Encoding utf8 -Value "try { & '$Script' $Arguments *> '$log' } finally { New-Item '$done' -Force | Out-Null }"
$task = "GuiTestDesktop-$id"
$command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $wrapper"
& schtasks.exe /Create /TN $task /TR $command /SC ONCE /ST 23:59 /IT /RU $env:USERNAME /F | Out-Null
& schtasks.exe /Run /TN $task | Out-Null
if ($NoWait) { "started $task"; return }
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while (-not (Test-Path $done) -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 300 }
if (Test-Path $log) { Get-Content $log }
if (-not (Test-Path $done)) { "TIMED OUT after $TimeoutSeconds s" }
& schtasks.exe /Delete /TN $task /F 2>$null | Out-Null
Remove-Item $wrapper, $done, $log -ErrorAction SilentlyContinue
