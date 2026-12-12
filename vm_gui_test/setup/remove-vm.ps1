# Turns off and deletes a GUI-test VM with its checkpoints and its folder. Refuses to delete a folder that is not
# below <Root> (normally VM_ROOT), so it can never remove anything else. No elevation needed.
#
#   remove-vm.ps1 -Name <vm> -Root <VM_ROOT>
param([Parameter(Mandatory)][string]$Name, [Parameter(Mandatory)][string]$Root)
$ErrorActionPreference = 'Stop'
Import-Module Hyper-V -ErrorAction Stop
$vm = Get-VM -Name $Name -ErrorAction SilentlyContinue
if (-not $vm) { "no VM named $Name"; return }
$rootFull = [IO.Path]::GetFullPath($Root).TrimEnd('\') + '\'
$folder = [IO.Path]::GetFullPath($vm.Path).TrimEnd('\')
if (-not ($folder + '\').StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase) -or ($folder + '\') -eq $rootFull) {
    throw "VM '$Name' lives in '$folder', which is not below '$Root'; delete it by hand."
}
$disks = @(Get-VMHardDiskDrive -VM $vm | ForEach-Object Path)
if ($vm.State -ne 'Off') { Stop-VM -VM $vm -TurnOff -Force }
Get-VMSnapshot -VM $vm | Remove-VMSnapshot -IncludeAllChildSnapshots -Confirm:$false -ErrorAction SilentlyContinue
Remove-VM -VM $vm -Force
for ($i = 0; $i -lt 60 -and ($disks | Where-Object { Test-Path $_ }); $i++) {
    Start-Sleep -Seconds 1
    foreach ($d in $disks) { Remove-Item $d -Force -ErrorAction SilentlyContinue }
}
Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue
"removed $Name ($folder)"
