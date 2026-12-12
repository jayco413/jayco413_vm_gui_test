# Runs once in the Windows test VM at the first sign-in (from the seed disk, started by autounattend.xml).
# Installs the OpenSSH server from the seed disk, lets the host's test key sign in (key only), makes PowerShell the
# SSH shell, and keeps the desktop awake and unlocked for GUI tests. Logs to C:\GuiTest\firstlogon.log.
param([Parameter(Mandatory)][string]$Seed)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force 'C:\GuiTest' | Out-Null
Start-Transcript -Path 'C:\GuiTest\firstlogon.log' -Force | Out-Null
try {
    'step: OpenSSH server'
    if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
        $p = Start-Process msiexec.exe -ArgumentList '/i', (Join-Path $Seed 'OpenSSH-Win64.msi'), '/qn', '/norestart' -Wait -PassThru
        if ($p.ExitCode -notin 0, 3010) { throw "OpenSSH install failed: $($p.ExitCode)" }
    }
    Set-Service sshd -StartupType Automatic
    $config = 'C:\ProgramData\ssh\sshd_config'
    if (-not (Test-Path $config)) { Start-Service sshd; Stop-Service sshd }
    $text = Get-Content $config -Raw
    $text = $text -replace '(?m)^#?PasswordAuthentication .*$', 'PasswordAuthentication no'
    Set-Content -Path $config -Value $text -Encoding ascii
    if (-not (Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server (sshd)' -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
    }
    # The test user is an administrator, so sshd reads its keys from this file (Administrators and SYSTEM only).
    $keys = 'C:\ProgramData\ssh\administrators_authorized_keys'
    Copy-Item (Join-Path $Seed 'authorized_keys') $keys -Force
    & icacls.exe $keys /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' | Out-Null
    New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -Value "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -PropertyType String -Force | Out-Null
    Start-Service sshd

    'step: stay awake, no lock screen, quiet'
    & powercfg.exe /change monitor-timeout-ac 0
    & powercfg.exe /change standby-timeout-ac 0
    & powercfg.exe /change hibernate-timeout-ac 0
    New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Personalization' | Out-Null
    Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Personalization' -Name NoLockScreen -Value 1 -Type DWord
    Set-ItemProperty 'HKCU:\Control Panel\Desktop' -Name ScreenSaveActive -Value '0'
    New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' | Out-Null
    Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' -Name NoAutoRebootWithLoggedOnUsers -Value 1 -Type DWord
    New-Item -Force 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent' | Out-Null
    Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\CloudContent' -Name DisableWindowsConsumerFeatures -Value 1 -Type DWord
    New-Item -Force 'HKCU:\Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement' | Out-Null
    Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\UserProfileEngagement' -Name ScoobeSystemSettingEnabled -Value 0 -Type DWord
    # Console programs started on the desktop (the harness's scheduled tasks) open in the classic console host, which
    # honours a hidden window style; Windows Terminal would show a window that can take the focus.
    New-Item -Force 'HKCU:\Console\%%Startup' | Out-Null
    Set-ItemProperty 'HKCU:\Console\%%Startup' -Name DelegationConsole -Value '{B23D10C0-E52E-411E-9D5B-C09FDF709C7D}'
    Set-ItemProperty 'HKCU:\Console\%%Startup' -Name DelegationTerminal -Value '{B23D10C0-E52E-411E-9D5B-C09FDF709C7D}'
    # Succeeds, but throws when a more specific scope (this script's Bypass) overrides it.
    try { Set-ExecutionPolicy RemoteSigned -Scope LocalMachine -Force } catch [System.Security.SecurityException] { }

    Write-VolumeCache -DriveLetter C  # the host may power the VM off soon after it sees the marker
    Set-Content 'C:\GuiTest\installed.txt' (Get-Date -Format o)
    Write-VolumeCache -DriveLetter C
    'done'
}
catch { "FAILED: $($_.Exception.Message)" }
finally { Stop-Transcript | Out-Null }
