# Creates a Generation 2 Hyper-V VM for GUI testing, with its configuration and disk in <Folder>, and boot media
# attached. Runs without elevation for members of the local "Hyper-V Administrators" group.
#
#   new-vm.ps1 -Name <vm> -Folder <VM_ROOT\Hyper-V\vm> -Switch <switch> -MemoryGB 8 -Cpus 4 -DiskGB 64
#              -Dvd '<install.iso>|<seed.iso>' -SecureBootTemplate MicrosoftWindows|MicrosoftUEFICertificateAuthority
#              [-Tpm] [-DvdFirst]
param(
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][string]$Folder,
    [Parameter(Mandatory)][string]$Switch,
    [int]$MemoryGB = 8,
    [int]$Cpus = 4,
    [int]$DiskGB = 64,
    [string[]]$Dvd = @(),
    [string]$SecureBootTemplate = 'MicrosoftWindows',
    [switch]$Tpm,
    [switch]$DvdFirst
)
$ErrorActionPreference = 'Stop'
# powershell.exe -File passes a list as one string: accept "a.iso|b.iso" as well.
$Dvd = @($Dvd | ForEach-Object { $_ -split '\|' } | Where-Object { $_ })
Import-Module Hyper-V -ErrorAction Stop
if (Get-VM -Name $Name -ErrorAction SilentlyContinue) { throw "A VM named '$Name' already exists." }
if (-not (Get-VMSwitch -Name $Switch -ErrorAction SilentlyContinue)) {
    throw "No Hyper-V switch named '$Switch'. Run setup\Install-HostPrerequisites.ps1 once (elevated), or set 'switch' in your settings."
}
$parent = Split-Path $Folder -Parent
New-Item -ItemType Directory -Force $parent | Out-Null
$disk = Join-Path $Folder "Virtual Hard Disks\$Name.vhdx"
if (Test-Path $disk) { throw "$disk already exists." }
New-Item -ItemType Directory -Force (Split-Path $disk) | Out-Null

# -Path is the parent: Hyper-V puts the configuration in <parent>\<Name>.
$vm = New-VM -Name $Name -Generation 2 -MemoryStartupBytes ([int64]$MemoryGB * 1GB) -NewVHDPath $disk -NewVHDSizeBytes ([int64]$DiskGB * 1GB) -Path $parent -SwitchName $Switch
Set-VM -VM $vm -ProcessorCount $Cpus -StaticMemory -AutomaticCheckpointsEnabled $false -CheckpointType Standard -AutomaticStopAction ShutDown
Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate $SecureBootTemplate
Enable-VMIntegrationService -VM $vm -Name 'Guest Service Interface' -ErrorAction SilentlyContinue
$tpmEnabled = $false
if ($Tpm) {
    # A virtual TPM needs a key protector, which needs the host's local guardian. Creating that guardian the first
    # time may need elevation; without it the VM simply has no TPM (the Windows answer file skips the TPM check).
    try { Set-VMKeyProtector -VM $vm -NewLocalKeyProtector; Enable-VMTPM -VM $vm; $tpmEnabled = $true }
    catch { Write-Warning "No virtual TPM: $($_.Exception.Message)" }
}
$drives = @()
foreach ($iso in $Dvd) { $drives += Add-VMDvdDrive -VM $vm -Path $iso -Passthru }
$hdd = Get-VMHardDiskDrive -VM $vm
$net = Get-VMNetworkAdapter -VM $vm
$order = if ($DvdFirst) { @($drives | Select-Object -First 1) + @($hdd) + @($net) } else { @($hdd) + @($drives | Select-Object -First 1) + @($net) }
Set-VMFirmware -VM $vm -BootOrder $order
[ordered]@{ name = $Name; path = (Get-VM -Name $Name).Path; disk = $disk; tpm = $tpmEnabled } | ConvertTo-Json -Compress
