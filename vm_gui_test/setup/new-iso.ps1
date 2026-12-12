# Writes the files of a folder into a small ISO image (ISO 9660 + Joliet), with Windows' built-in IMAPI2
# file-system image COM object: no extra tools and no elevation. Used for the unattended-install seed media
# (cloud-init "CIDATA" for Ubuntu, autounattend.xml for Windows).
#
#   new-iso.ps1 -Source <folder> -Out <file.iso> [-Label CIDATA]
param([Parameter(Mandatory)][string]$Source, [Parameter(Mandatory)][string]$Out, [string]$Label = 'SEED')
$ErrorActionPreference = 'Stop'
if (-not ('GuiTest.IsoWriter' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices.ComTypes;
namespace GuiTest {
    public static class IsoWriter {
        public static void Save(object comStream, string path) {
            IStream stream = (IStream)comStream;
            STATSTG stat;
            stream.Stat(out stat, 1);
            byte[] buffer = new byte[65536];
            IntPtr read = System.Runtime.InteropServices.Marshal.AllocHGlobal(sizeof(int));
            try {
                using (FileStream file = File.Create(path)) {
                    long left = stat.cbSize;
                    while (left > 0) {
                        stream.Read(buffer, buffer.Length, read);
                        int n = System.Runtime.InteropServices.Marshal.ReadInt32(read);
                        if (n <= 0) break;
                        file.Write(buffer, 0, n);
                        left -= n;
                    }
                }
            } finally { System.Runtime.InteropServices.Marshal.FreeHGlobal(read); }
        }
    }
}
'@
}
$image = New-Object -ComObject IMAPI2FS.MsftFileSystemImage
$image.FileSystemsToCreate = 3   # ISO 9660 + Joliet
$image.VolumeName = $Label
$image.Root.AddTree((Resolve-Path $Source).Path, $false)
$result = $image.CreateResultImage()
[GuiTest.IsoWriter]::Save($result.ImageStream, [IO.Path]::GetFullPath($Out))
"wrote $Out"
