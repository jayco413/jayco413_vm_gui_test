# Runs in the Windows test VM's desktop session (through run-on-desktop.ps1): (re)starts the app described by a
# JSON launch file, waits for its main window, places it, brings it to the front and prints a JSON line.
#
# Launch file: { "app": "C:\\...\\App.exe", "args": ["..."], "env": {"NAME": "value"}, "unset_env": ["NAME"],
#                "cwd": "C:\\...", "process": "App", "state_file": "C:\\...\\state.json" | null,
#                "window": {"x": 0, "y": 0, "width": 1000, "height": 700} | {"maximize": true} | null,
#                "timeout": 60 }
param([Parameter(Mandatory)][string]$Spec)
$ErrorActionPreference = 'Stop'
$s = Get-Content $Spec -Raw | ConvertFrom-Json
Add-Type -Namespace GuiTest -Name Win -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int cmd);
[DllImport("user32.dll")] public static extern bool SetWindowPos(System.IntPtr h, System.IntPtr after, int x, int y, int cx, int cy, uint flags);
'@
[GuiTest.Win]::SetProcessDPIAware() | Out-Null
$process = if ($s.process) { $s.process } else { [IO.Path]::GetFileNameWithoutExtension($s.app) }
Get-Process $process -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500
if ($s.state_file) { Remove-Item $s.state_file -ErrorAction SilentlyContinue }
foreach ($name in @($s.unset_env)) { if ($name) { Remove-Item "Env:\$name" -ErrorAction SilentlyContinue } }
if ($s.env) { foreach ($p in $s.env.PSObject.Properties) { Set-Item "Env:\$($p.Name)" $p.Value } }
$start = @{ FilePath = $s.app; PassThru = $true }
if (@($s.args).Count -gt 0) { $start.ArgumentList = @($s.args | ForEach-Object { if ($_ -match '\s') { "`"$_`"" } else { $_ } }) }
$start.WorkingDirectory = if ($s.cwd) { $s.cwd } else { Split-Path $s.app }
$p = Start-Process @start
$timeout = if ($s.timeout) { [int]$s.timeout } else { 60 }
$deadline = (Get-Date).AddSeconds($timeout)
while ((Get-Date) -lt $deadline) {
    $p.Refresh()
    if ($p.HasExited) { break }
    if ($p.MainWindowHandle -ne [IntPtr]::Zero -and (-not $s.state_file -or (Test-Path $s.state_file))) { break }
    Start-Sleep -Milliseconds 250
}
Start-Sleep -Seconds 1
$p.Refresh()
if ($p.HasExited) { [ordered]@{ started = $false; exit_code = $p.ExitCode } | ConvertTo-Json -Compress; return }
$h = $p.MainWindowHandle
if ($s.window) {
    if ($s.window.maximize) { [GuiTest.Win]::ShowWindow($h, 3) | Out-Null }
    elseif ($null -ne $s.window.width) { [GuiTest.Win]::SetWindowPos($h, [IntPtr]::Zero, [int]$s.window.x, [int]$s.window.y, [int]$s.window.width, [int]$s.window.height, 0x40) | Out-Null }
}
[GuiTest.Win]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Seconds 1
$p.Refresh()
[ordered]@{ started = $true; pid = $p.Id; title = $p.MainWindowTitle } | ConvertTo-Json -Compress
