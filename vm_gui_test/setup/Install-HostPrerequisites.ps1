# One-time host setup for vm-gui-test. This is the ONLY part of vm-gui-test that needs an elevated shell;
# everything else (creating, starting, stopping, restoring and testing VMs) runs as a normal user.
#
#   Start an elevated PowerShell, then:
#   .\setup\Install-HostPrerequisites.ps1 [-User DOMAIN\name] [-Switch 'Default Switch'] [-ExternalAdapter 'Ethernet']
#
# It:
#   1. turns on Hyper-V (Windows 10/11 Pro, Enterprise or Education) if it is off; a restart is then needed;
#   2. adds the user to the local "Hyper-V Administrators" group (takes effect at the user's next sign-in);
#   3. makes sure the virtual switch exists: "Default Switch" comes with Hyper-V on Windows 10/11; any other name is
#      created as an external switch on -ExternalAdapter (the VMs then get addresses from your network's DHCP);
#   4. creates the VM_ROOT folder if it is missing.
# It is safe to run again; it changes only what is missing.
param(
    [string]$User = "$env:USERDOMAIN\$env:USERNAME",
    [string]$Switch = 'Default Switch',
    [string]$ExternalAdapter,
    [string]$VmRoot = $(if ([Environment]::GetEnvironmentVariable('VM_ROOT', 'User')) { [Environment]::GetEnvironmentVariable('VM_ROOT', 'User') } else { Join-Path $env:USERPROFILE 'VirtualMachines' })
)
$ErrorActionPreference = 'Stop'
$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this script from an elevated PowerShell (it is the only vm-gui-test step that needs one).'
}

$feature = Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All
if ($feature.State -ne 'Enabled') {
    Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -All -NoRestart | Out-Null
    'Hyper-V turned on. Restart Windows, then run this script again to finish.'
    return
}
'Hyper-V: on'

$group = Get-LocalGroup -SID 'S-1-5-32-578'   # Hyper-V Administrators, whatever the display language
$short = $User.Split('\')[-1]
if (Get-LocalGroupMember -Group $group | Where-Object { $_.Name -eq $User -or $_.Name.Split('\')[-1] -eq $short }) {
    "$User is already in '$($group.Name)'"
}
else {
    Add-LocalGroupMember -Group $group -Member $User
    "$User added to '$($group.Name)': sign out and in (or restart) before using vm-gui-test."
}

Import-Module Hyper-V
if (Get-VMSwitch -Name $Switch -ErrorAction SilentlyContinue) { "switch '$Switch': present" }
elseif ($Switch -eq 'Default Switch') {
    throw "Hyper-V's 'Default Switch' is missing. Restart Windows (Hyper-V creates it at start-up), or pass -Switch <name> -ExternalAdapter <adapter> to create your own."
}
else {
    if (-not $ExternalAdapter) {
        $ExternalAdapter = (Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1 | Get-NetAdapter).Name
    }
    New-VMSwitch -Name $Switch -NetAdapterName $ExternalAdapter -AllowManagementOS $true | Out-Null
    "switch '$Switch' created on adapter '$ExternalAdapter'"
}

New-Item -ItemType Directory -Force (Join-Path $VmRoot 'Hyper-V'), (Join-Path $VmRoot 'iso') | Out-Null
"VM_ROOT folder: $VmRoot"
if (-not [Environment]::GetEnvironmentVariable('VM_ROOT', 'User')) {
    "Tip: set VM_ROOT for your user if VMs should live elsewhere: [Environment]::SetEnvironmentVariable('VM_ROOT', '<folder>', 'User')"
}
'Host prerequisites are in place.'
