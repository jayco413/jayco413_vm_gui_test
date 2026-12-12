# Injects mouse and keyboard input into a Hyper-V VM from the host, through the Hyper-V WMI provider
# (Msvm_SyntheticMouse, Msvm_Keyboard). Unlike SendInput inside the guest, this works with no console window
# attached. Coordinates are guest screen pixels. Needs membership of the local "Hyper-V Administrators" group,
# never an elevated shell.
#
#   hv-input.ps1 -Vm <name> -Steps 'move:x,y;click;wait:100;key:13'
#   hv-input.ps1 -Vm <name> -Stdin      one step list per input line; prints "ok" or "error: ..." per line
#
# Steps: move:x,y  click[:button]  down[:button]  up[:button]  key:VK  combo:VK+VK[+VK]  text:ascii  wait:ms
# Buttons: 1 left (default), 2 right, 3 middle.
param([Parameter(Mandatory)][string]$Vm, [string]$Steps, [switch]$Stdin, [int]$StepDelayMs = 60)
$ErrorActionPreference = 'Stop'
$cs = Get-CimInstance -Namespace root\virtualization\v2 -ClassName Msvm_ComputerSystem -Filter "ElementName='$($Vm -replace "'", "''")'"
if (-not $cs) { throw "No Hyper-V VM named '$Vm' (or you are not in the local Hyper-V Administrators group)." }
$mouse = Get-CimAssociatedInstance -InputObject $cs -ResultClassName Msvm_SyntheticMouse
$keyboard = Get-CimAssociatedInstance -InputObject $cs -ResultClassName Msvm_Keyboard

function Invoke-Hv($target, [string]$method, [hashtable]$arguments) {
    if (-not $target) { throw "The VM has no device for $method (is it running?)." }
    $r = Invoke-CimMethod -InputObject $target -MethodName $method -Arguments $arguments
    if ($r.ReturnValue -ne 0) { throw "$method returned $($r.ReturnValue)" }
}

function Invoke-Steps([string]$list) {
    foreach ($step in $list -split ';') {
        if (-not $step.Trim()) { continue }
        $kind, $arg = $step.Trim() -split ':', 2
        $button = if ($arg -match '^\d$') { [uint32]$arg } else { [uint32]1 }
        switch ($kind) {
            'move' { $x, $y = $arg -split ','; Invoke-Hv $mouse SetAbsolutePosition @{ HorizontalPosition = [int]$x; VerticalPosition = [int]$y } }
            'down' { Invoke-Hv $mouse SetButtonState @{ ButtonIndex = $button; IsDown = $true } }
            'up' { Invoke-Hv $mouse SetButtonState @{ ButtonIndex = $button; IsDown = $false } }
            'click' { Invoke-Hv $mouse ClickButton @{ ButtonIndex = $button } }
            'key' { Invoke-Hv $keyboard TypeKey @{ KeyCode = [int]$arg } }
            'combo' {
                $keys = @($arg -split '\+' | ForEach-Object { [int]$_ })
                foreach ($k in $keys[0..($keys.Count - 2)]) { Invoke-Hv $keyboard PressKey @{ KeyCode = $k } }
                Invoke-Hv $keyboard TypeKey @{ KeyCode = $keys[-1] }
                foreach ($k in $keys[($keys.Count - 2)..0]) { Invoke-Hv $keyboard ReleaseKey @{ KeyCode = $k } }
            }
            'text' { Invoke-Hv $keyboard TypeText @{ asciiText = $arg } }
            'wait' { Start-Sleep -Milliseconds ([int]$arg) }
            default { throw "unknown step '$kind'" }
        }
        Start-Sleep -Milliseconds $StepDelayMs
    }
}

if ($Stdin) {
    while ($null -ne ($line = [Console]::In.ReadLine())) {
        try { Invoke-Steps $line; [Console]::Out.WriteLine('ok') }
        catch { [Console]::Out.WriteLine("error: $($_.Exception.Message)") }
        [Console]::Out.Flush()
    }
}
else {
    Invoke-Steps $Steps
    'ok'
}
