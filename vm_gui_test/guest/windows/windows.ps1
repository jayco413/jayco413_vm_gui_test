# Runs in the Windows test VM's desktop session (through run-on-desktop.ps1): prints the visible top-level windows
# as JSON lines {"title", "process", "pid", "rect": [x, y, w, h], "foreground"}. Used to wait for and check windows
# of apps that do not write a state file.
param([string]$Process)
Add-Type -Namespace GuiTest -Name Enum -MemberDefinition @'
public delegate bool EnumProc(System.IntPtr h, System.IntPtr l);
[DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, System.IntPtr l);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(System.IntPtr h);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(System.IntPtr h, System.Text.StringBuilder s, int n);
[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr h, out uint pid);
[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool GetWindowRect(System.IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
public struct RECT { public int Left, Top, Right, Bottom; }
'@
[GuiTest.Enum]::SetProcessDPIAware() | Out-Null
$foreground = [GuiTest.Enum]::GetForegroundWindow()
$names = @{}
# Output written inside the callback is lost (it runs as a delegate), so collect the lines and print them after.
$lines = New-Object Collections.Generic.List[string]
[GuiTest.Enum]::EnumWindows({
        param($h, $l)
        if ([GuiTest.Enum]::IsWindowVisible($h)) {
            $sb = New-Object Text.StringBuilder 512
            [GuiTest.Enum]::GetWindowText($h, $sb, 512) | Out-Null
            if ($sb.Length -gt 0) {
                $windowPid = [uint32]0
                [GuiTest.Enum]::GetWindowThreadProcessId($h, [ref]$windowPid) | Out-Null
                if (-not $names.ContainsKey($windowPid)) { $names[$windowPid] = (Get-Process -Id $windowPid -ErrorAction SilentlyContinue).ProcessName }
                if (-not $Process -or $names[$windowPid] -eq $Process) {
                    $r = New-Object GuiTest.Enum+RECT
                    [GuiTest.Enum]::GetWindowRect($h, [ref]$r) | Out-Null
                    $lines.Add(([ordered]@{ title = $sb.ToString(); process = $names[$windowPid]; pid = $windowPid
                            rect = @($r.Left, $r.Top, ($r.Right - $r.Left), ($r.Bottom - $r.Top)); foreground = ($h -eq $foreground) } | ConvertTo-Json -Compress))
                }
            }
        }
        $true
    }, [IntPtr]::Zero) | Out-Null
$lines
