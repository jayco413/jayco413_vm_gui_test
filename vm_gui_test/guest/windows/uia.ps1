# Runs in the Windows test VM's desktop session (through run-on-desktop.ps1): drives an app through UI
# Automation, which needs no mouse or keyboard, and also checks that controls have accessible names.
#
#   uia.ps1 -Process <name> -Steps 'expand:File;invoke:Open...;set:File name=C:\x.pdf;toggle:Option;wait:500;list'
#
# Steps: invoke:Name  expand:Name  collapse:Name  toggle:Name  set:Name=text  focus:Name  exists:Name  wait:ms
#        windows (prints the process's top-level window titles)  list (prints every named control)
# Names are matched exactly, dialogs and popups first, then the main window. Prints one line per step; a step that
# fails prints "error: ..." and stops.
param([Parameter(Mandatory)][string]$Process, [Parameter(Mandatory)][string]$Steps, [int]$FindTimeoutMs = 5000)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$Tree = [System.Windows.Automation.TreeScope]
$app = Get-Process $Process -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -First 1
if (-not $app) { $app = Get-Process $Process -ErrorAction SilentlyContinue | Select-Object -First 1 }
if (-not $app) { "error: process $Process is not running"; return }

function Get-Roots {
    $condition = New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty, $app.Id)
    $main = $app.MainWindowHandle
    @($A::RootElement.FindAll($Tree::Children, $condition)) | Sort-Object { if ($_.Current.NativeWindowHandle -eq [int]$main) { 1 } else { 0 } }
}

function Get-SearchRoots {
    $windowCondition = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Window)
    $roots = @(Get-Roots)
    $dialogs = foreach ($root in $roots) { @($root.FindAll($Tree::Descendants, $windowCondition)) }
    @($dialogs) + @($roots)
}

function Find-Named([string]$name, $pattern) {
    $condition = New-Object System.Windows.Automation.PropertyCondition($A::NameProperty, $name)
    $deadline = (Get-Date).AddMilliseconds($FindTimeoutMs)
    do {
        foreach ($root in Get-SearchRoots) {
            foreach ($found in $root.FindAll($Tree::Descendants, $condition)) {
                if (-not $pattern) { return $found }
                $result = $null
                if ($found.TryGetCurrentPattern($pattern, [ref]$result)) { return $result }
            }
        }
        Start-Sleep -Milliseconds 250
    } while ((Get-Date) -lt $deadline)
    $what = if ($pattern) { " supporting $($pattern.ProgrammaticName)" } else { '' }
    throw "nothing named '$name'$what"
}

foreach ($step in $Steps -split ';') {
    if (-not $step.Trim()) { continue }
    $kind, $arg = $step.Trim() -split ':', 2
    try {
        switch ($kind) {
            'invoke' { (Find-Named $arg ([System.Windows.Automation.InvokePattern]::Pattern)).Invoke(); "ok invoke $arg" }
            'expand' { (Find-Named $arg ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)).Expand(); "ok expand $arg" }
            'collapse' { (Find-Named $arg ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)).Collapse(); "ok collapse $arg" }
            'toggle' { (Find-Named $arg ([System.Windows.Automation.TogglePattern]::Pattern)).Toggle(); "ok toggle $arg" }
            'set' {
                $name, $text = $arg -split '=', 2
                (Find-Named $name ([System.Windows.Automation.ValuePattern]::Pattern)).SetValue($text)
                "ok set $name"
            }
            'focus' { (Find-Named $arg $null).SetFocus(); "ok focus $arg" }
            'exists' { Find-Named $arg $null | Out-Null; "ok exists $arg" }
            'wait' { Start-Sleep -Milliseconds ([int]$arg); "ok wait $arg" }
            'windows' { foreach ($root in Get-Roots) { "window: $($root.Current.Name)" } }
            'list' {
                foreach ($root in Get-Roots) {
                    "[window] $($root.Current.Name)"
                    foreach ($e in $root.FindAll($Tree::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
                        if ($e.Current.Name) { "  $($e.Current.ControlType.ProgrammaticName -replace 'ControlType.', ''): $($e.Current.Name)" }
                    }
                }
            }
            default { throw "unknown step '$kind'" }
        }
    }
    catch { "error: $kind ${arg}: $($_.Exception.Message)"; return }
}
