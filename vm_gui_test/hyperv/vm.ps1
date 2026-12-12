# Host-side Hyper-V primitives for one VM, printed as JSON. Needs membership of the local "Hyper-V
# Administrators" group, never an elevated shell.
#
#   vm.ps1 -Name <vm> -Action info|start|stop|turnoff|restart|restore|checkpoint|remove-checkpoint|eject|rename|exists
#          [-Checkpoint clean] [-NewName name]
#
# info: state, heartbeat, IPv4 addresses (from the guest's KVP integration service, else the host's neighbor table
# for the VM's MAC address), checkpoints, paths.
param(
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][ValidateSet('info', 'start', 'stop', 'turnoff', 'restart', 'restore', 'checkpoint', 'remove-checkpoint', 'eject', 'rename', 'exists')][string]$Action,
    [string]$Checkpoint = 'clean',
    [string]$NewName
)
$ErrorActionPreference = 'Stop'
Import-Module Hyper-V -ErrorAction Stop

function Get-Ipv4([object]$vm) {
    $ips = @()
    foreach ($adapter in @(Get-VMNetworkAdapter -VM $vm)) {
        $ips += @($adapter.IPAddresses | Where-Object { $_ -match '^\d+\.\d+\.\d+\.\d+$' -and $_ -notlike '169.254.*' })
        if (-not $ips -and $adapter.MacAddress) {
            $mac = ($adapter.MacAddress -replace '(..)(?!$)', '$1-').ToUpper()
            $ips += @(Get-NetNeighbor -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                Where-Object { $_.LinkLayerAddress -eq $mac -and $_.State -ne 'Unreachable' -and $_.IPAddress -notlike '169.254.*' } |
                ForEach-Object IPAddress)
        }
    }
    @($ips | Select-Object -Unique)
}

if ($Action -eq 'exists') {
    @{ exists = [bool](Get-VM -Name $Name -ErrorAction SilentlyContinue) } | ConvertTo-Json -Compress
    return
}
$vm = Get-VM -Name $Name -ErrorAction SilentlyContinue
if (-not $vm) {
    throw "No Hyper-V VM named '$Name'. Create it with 'python -m vm_gui_test vm create', or check that you are in the local Hyper-V Administrators group (sign out and in after being added)."
}
switch ($Action) {
    'start' { if ($vm.State -ne 'Running') { Start-VM -VM $vm } }
    'stop' { if ($vm.State -ne 'Off') { Stop-VM -VM $vm -Force } }
    'turnoff' { if ($vm.State -ne 'Off') { Stop-VM -VM $vm -TurnOff -Force } }
    # A guest shutdown, not Restart-VM's hard reset: a reset can lose file data the guest has not flushed yet.
    'restart' { if ($vm.State -ne 'Off') { Stop-VM -VM $vm -Force }; Start-VM -VM $vm }
    'restore' {
        $cp = Get-VMSnapshot -VM $vm -Name $Checkpoint -ErrorAction SilentlyContinue
        if (-not $cp) { throw "VM '$Name' has no checkpoint named '$Checkpoint'." }
        Restore-VMSnapshot -VMSnapshot $cp -Confirm:$false
        if ((Get-VM -Name $Name).State -ne 'Running') { Start-VM -Name $Name }
    }
    'checkpoint' {
        Get-VMSnapshot -VM $vm -Name $Checkpoint -ErrorAction SilentlyContinue | Remove-VMSnapshot -Confirm:$false
        Set-VM -VM $vm -CheckpointType Standard
        Checkpoint-VM -VM $vm -SnapshotName $Checkpoint
    }
    'remove-checkpoint' { Get-VMSnapshot -VM $vm -Name $Checkpoint -ErrorAction SilentlyContinue | Remove-VMSnapshot -Confirm:$false }
    'eject' { Get-VMDvdDrive -VM $vm | ForEach-Object { Set-VMDvdDrive -VMDvdDrive $_ -Path $null } }
    'rename' { Rename-VM -VM $vm -NewName $NewName; $Name = $NewName }
}
$vm = Get-VM -Name $Name
[ordered]@{
    name        = $vm.Name
    state       = "$($vm.State)"
    heartbeat   = "$($vm.Heartbeat)"
    uptime_s    = [int]$vm.Uptime.TotalSeconds
    ipv4        = @(Get-Ipv4 $vm)
    checkpoints = @(Get-VMSnapshot -VM $vm | ForEach-Object Name)
    path        = $vm.Path
    disks       = @(Get-VMHardDiskDrive -VM $vm | ForEach-Object Path)
    dvds        = @(Get-VMDvdDrive -VM $vm | ForEach-Object Path)
} | ConvertTo-Json -Compress
