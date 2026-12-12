# Saves a PNG of a Hyper-V VM's screen from the host without touching the guest
# (Msvm_VirtualSystemManagementService.GetVirtualSystemThumbnailImage, 16-bit RGB565).
# The size defaults to the guest's current resolution. Needs membership of the local "Hyper-V Administrators"
# group, never an elevated shell.
#
#   hv-shot.ps1 -Vm <name> -Out <file.png> [-Width w -Height h]
param([Parameter(Mandatory)][string]$Vm, [Parameter(Mandatory)][string]$Out, [int]$Width = 0, [int]$Height = 0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$ns = 'root\virtualization\v2'
$name = $Vm -replace "'", "''"
$cs = Get-CimInstance -Namespace $ns -ClassName Msvm_ComputerSystem -Filter "ElementName='$name'"
if (-not $cs) { throw "No Hyper-V VM named '$Vm' (or you are not in the local Hyper-V Administrators group)." }
if ($Width -le 0 -or $Height -le 0) {
    $head = Get-CimAssociatedInstance -InputObject $cs -ResultClassName Msvm_VideoHead | Select-Object -First 1
    $Width = if ($head -and $head.CurrentHorizontalResolution) { [int]$head.CurrentHorizontalResolution } else { 1024 }
    $Height = if ($head -and $head.CurrentVerticalResolution) { [int]$head.CurrentVerticalResolution } else { 768 }
}
$service = Get-CimInstance -Namespace $ns -ClassName Msvm_VirtualSystemManagementService
$settings = Get-CimInstance -Namespace $ns -ClassName Msvm_VirtualSystemSettingData -Filter "ElementName='$name' AND VirtualSystemType='Microsoft:Hyper-V:System:Realized'"
$r = Invoke-CimMethod -InputObject $service -MethodName GetVirtualSystemThumbnailImage -Arguments @{ TargetSystem = $settings; WidthPixels = [uint16]$Width; HeightPixels = [uint16]$Height }
if ($r.ReturnValue -ne 0) { throw "GetVirtualSystemThumbnailImage returned $($r.ReturnValue)" }
$bmp = New-Object Drawing.Bitmap $Width, $Height, ([Drawing.Imaging.PixelFormat]::Format16bppRgb565)
$data = $bmp.LockBits((New-Object Drawing.Rectangle 0, 0, $Width, $Height), 'WriteOnly', $bmp.PixelFormat)
for ($y = 0; $y -lt $Height; $y++) {
    [Runtime.InteropServices.Marshal]::Copy($r.ImageData, $y * $Width * 2, [IntPtr]($data.Scan0.ToInt64() + $y * $data.Stride), $Width * 2)
}
$bmp.UnlockBits($data)
$bmp.Save($Out, [Drawing.Imaging.ImageFormat]::Png)
"saved $Out ${Width}x$Height"
