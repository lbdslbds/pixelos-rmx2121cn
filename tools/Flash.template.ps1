#requires -Version 5.1
[CmdletBinding()]
param([ValidateSet('Offline','Check','Install','Rollback')][string]$Mode = 'Offline')
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$script:Root = $PSScriptRoot
$script:Adb = Join-Path $PSScriptRoot 'tools\adb.exe'
$script:ManifestHash = '__MANIFEST_SHA256__'
$script:Serial = ''
$script:Size = [long]8388608000
$script:Chunk = 32MB
$script:Block = 4MB
$script:Super = '/dev/block/by-name/super'

function Get-FileDigest([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Test-PackageFile([string]$Name, [long]$Bytes, [string]$Digest) {
    if ($Digest -notmatch '^[0-9a-f]{64}$') { throw 'Invalid SHA-256.' }
    $path = Join-Path $script:Root $Name
    $file = Get-Item -LiteralPath $path -Force
    if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $file.Length -ne $Bytes) { throw "Invalid file or size for $Name" }
    if ((Get-FileDigest $path) -ne $Digest) { throw "Checksum mismatch for $Name" }
    Write-Host "SHA-256 OK  $Name"
}
function Read-Package {
    $path = Join-Path $script:Root 'manifest.json'
    if ((Get-FileDigest $path) -ne $script:ManifestHash) { throw 'Manifest differs from this installer.' }
    $script:Info = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($script:Info.device -ne 'RMX2121CN' -or $script:Info.super.bytes -ne $script:Size) { throw 'Invalid target geometry.' }
    foreach ($n in @('adb.exe','AdbWinApi.dll','AdbWinUsbApi.dll')) {
        $entry = $script:Info.tools.$n
        Test-PackageFile "tools\$n" $entry.bytes $entry.sha256
    }
    if ($Mode -ne 'Rollback') {
        Test-PackageFile 'images\super.img' $script:Size $script:Info.super.sha256
    }
}
function Start-RecoveryProcess([string[]]$Parameters) {
    $pi = New-Object Diagnostics.ProcessStartInfo
    $pi.FileName = $script:Adb
    $pi.Arguments = (($Parameters | ForEach-Object { '"' + $_.Replace('"','\"') + '"' }) -join ' ')
    $pi.UseShellExecute = $false
    $pi.CreateNoWindow = $true
    $pi.RedirectStandardOutput = $true
    $pi.RedirectStandardError = $true
    $proc = New-Object Diagnostics.Process
    $proc.StartInfo = $pi
    if (-not $proc.Start()) { throw 'Could not launch bundled adb.exe.' }
    return $proc
}
function Invoke-RecoveryAdb([string[]]$Parameters) {
    $proc = Start-RecoveryProcess $Parameters
    try {
        $stdout = $proc.StandardOutput.ReadToEndAsync()
        $stderr = $proc.StandardError.ReadToEndAsync()
        if (-not $proc.WaitForExit(1200000)) { $proc.Kill(); throw 'ADB timed out.' }
        $output = $stdout.GetAwaiter().GetResult()
        $detail = $stderr.GetAwaiter().GetResult()
        if ($proc.ExitCode -ne 0) { throw "ADB failed. $detail $output" }
        return $output.Trim()
    } finally { $proc.Dispose() }
}
function Invoke-RecoveryShell([string]$Command) {
    if ([string]::IsNullOrWhiteSpace($script:Serial)) { throw 'Missing target.' }
    return Invoke-RecoveryAdb @('-s',$script:Serial,'shell',$Command)
}
function Get-PartitionDigest([string]$Name) {
    if ($Name -notin @('super','boot','dtbo','vbmeta','vbmeta_system','vbmeta_vendor','recovery')) { throw 'Unknown partition.' }
    $value = Invoke-RecoveryShell "sha256sum /dev/block/by-name/$Name"
    if ($value -notmatch '^([0-9a-fA-F]{64})\s') { throw "Unable to read $Name." }
    return $Matches[1].ToLowerInvariant()
}
function Get-DeviceTag {
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($algorithm.ComputeHash([Text.Encoding]::UTF8.GetBytes($script:Serial)))).Replace('-','').ToLowerInvariant()
    } finally { $algorithm.Dispose() }
}
function Test-Recovery {
    $lines = @((Invoke-RecoveryAdb @('devices')).Split("`n") | Where-Object { $_ -match '^\S+\s+\S+' -and $_ -notmatch '^List of devices attached' })
    if ($lines.Count -ne 1 -or $lines[0] -notmatch '^([a-zA-Z0-9_-]+)\s+(device|recovery)\s*$') { throw 'Connect exactly one authorized USB phone in OrangeFox recovery.' }
    $id = $Matches[1]
    if ($script:Serial -and $id -cne $script:Serial) { throw 'Connected device changed.' }
    $script:Serial = $id
    $state = Invoke-RecoveryShell 'getprop ro.bootmode'
    $twrp = Invoke-RecoveryShell 'getprop ro.twrp.version'
    if ($state -ne 'recovery' -and [string]::IsNullOrWhiteSpace($twrp)) { throw 'Boot OrangeFox first.' }
    if ((Invoke-RecoveryShell 'getprop ro.product.device') -notin @('RMX2121','RMX2121CN')) { throw 'Wrong product.' }
    if ((Invoke-RecoveryShell 'id') -notmatch 'uid=0\(root\)') { throw 'Recovery root shell required.' }
    if ((Invoke-RecoveryShell "blockdev --getsize64 $script:Super") -ne [string]$script:Size) { throw 'Incorrect super size.' }
    foreach ($n in @('boot','dtbo','vbmeta','vbmeta_system','vbmeta_vendor','recovery')) {
        $entry = $script:Info.required.$n
        if ((Invoke-RecoveryShell "blockdev --getsize64 /dev/block/by-name/$n") -ne [string]$entry.bytes) { throw "Wrong $n size." }
        if ((Get-PartitionDigest $n) -notin @($entry.allowed)) { throw "Unrecognized $n. This build requires the matched 4.14 ALPHA5 base and OrangeFox." }
    }
    Write-Host 'RMX2121CN recovery, boot, DTBO, vbmeta and super geometry verified.'
}
function Get-SuperMounts {
    $paths = @('/system','/system_root','/vendor','/product','/odm','/system_ext')
    foreach ($n in @('my_product','my_engineering','my_heytap','my_stock','my_region','my_carrier','my_preload','my_company','my_manifest','my_bigball')) {
        $paths += "/$n","/mnt/vendor/$n"
    }
    $mounts = Invoke-RecoveryShell 'cat /proc/mounts'
    if ([string]::IsNullOrWhiteSpace($mounts) -or $mounts -notmatch '\s/proc\s') { throw 'Cannot verify mounts.' }
    foreach ($line in $mounts.Split("`n")) {
        $parts = $line.Split(' ')
        if ($parts.Count -lt 2) { continue }
        $where = $parts[1]
        if ($where -cin $paths) { $where }
        elseif ($parts[0] -match '^/dev/block/(mapper/|dm-\d+)' -and $where -notmatch '^/(data|metadata|sdcard|external_sd|mnt/user|data_mirror)(/|$)') { throw "Unknown active mapping at $where. Unmount logical partitions first." }
    }
}
function Dismount-Super {
    foreach ($where in @(Get-SuperMounts)) { $null = Invoke-RecoveryShell "umount $where" }
    if (@(Get-SuperMounts).Count) { throw 'Logical partition is still mounted.' }
}
function Read-Rollback {
    $dir = Join-Path $script:Root 'backup'
    if ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Invalid backup directory.' }
    $data = Get-Content -LiteralPath (Join-Path $dir 'verified.json') -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($data.deviceTag -cne (Get-DeviceTag) -or $data.bytes -ne $script:Size -or $data.rom -ne $script:Info.super.sha256) { throw 'Backup belongs to another phone or build.' }
    if ($data.sha256 -eq $script:Info.super.sha256) { throw 'Backup matches the new ROM.' }
    Test-PackageFile 'backup\previous-super.img' $script:Size $data.sha256
    return $data
}
function Save-Super([string]$Current) {
    $dir = Join-Path $script:Root 'backup'
    if (Test-Path -LiteralPath $dir) {
        $saved = Read-Rollback
        if ($saved.sha256 -ne $Current) { throw 'Existing backup differs from current super. Keep it safe and use a fresh extraction for another install.' }
        return
    }
    if ($Current -eq $script:Info.super.sha256) { throw 'PixelOS is already installed.' }
    $drive = New-Object System.IO.DriveInfo ([IO.Path]::GetPathRoot($script:Root))
    if ($drive.AvailableFreeSpace -lt ($script:Size + 1GB) -or $drive.DriveFormat -eq 'FAT32') { throw 'Keep 10 GiB free on a local large-file volume for backup.' }
    $temp = Join-Path $script:Root ('backup.pending-' + [guid]::NewGuid().ToString('N'))
    $null = [IO.Directory]::CreateDirectory($temp)
    $dest = Join-Path $temp 'previous-super.img'
    Write-Host 'Backing up the complete previous super. Wait for SHA-256 verification.'
    $file = [IO.File]::Open($dest,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try {
        $proc = Start-RecoveryProcess @('-s',$script:Serial,'exec-out',"cat $script:Super")
        try {
            $stderr = $proc.StandardError.ReadToEndAsync()
            $copy = $proc.StandardOutput.BaseStream.CopyToAsync($file,4MB)
            if (-not $proc.WaitForExit(2400000)) { $proc.Kill(); throw 'Backup timed out.' }
            $null = $copy.GetAwaiter().GetResult()
            $detail = $stderr.GetAwaiter().GetResult()
            if ($proc.ExitCode -ne 0 -or $file.Length -ne $script:Size) { throw "Incomplete backup. $detail" }
            $file.Flush($true)
        } finally { $proc.Dispose() }
    } finally { $file.Dispose() }
    if ((Get-FileDigest $dest) -ne $Current) { throw 'Backup mismatch. Nothing was written on the phone.' }
    $meta = [ordered]@{ deviceTag=(Get-DeviceTag); bytes=$script:Size; sha256=$Current; rom=$script:Info.super.sha256 }
    $meta | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $temp 'verified.json') -Encoding UTF8
    [IO.Directory]::Move($temp,$dir)
    Write-Host 'Verified backup stored in backup\previous-super.img. Keep the entire backup folder.'
}
function Write-Super([string]$Digest) {
    if ($Mode -eq 'Install') {
        if ($Digest -ne $script:Info.super.sha256) { throw 'Wrong install checksum.' }
        $relative = 'images\super.img'
    } elseif ($Mode -eq 'Rollback') {
        $relative = 'backup\previous-super.img'
    } else { throw 'Writing is not allowed in this mode.' }
    $path = Join-Path $script:Root $relative
    if ($script:Size % $script:Chunk -ne 0 -or $script:Chunk % $script:Block -ne 0) { throw 'Invalid block plan.' }
    $temp = Join-Path $script:Root ('transfer-' + [guid]::NewGuid().ToString('N') + '.tmp')
    $remote = '/tmp/pixelos-rmx2121cn-super.tmp'
    $buffer = New-Object byte[] $script:Chunk
    $hash = [Security.Cryptography.SHA256]::Create()
    $file = [IO.File]::Open($path,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try {
        if ($file.Length -ne $script:Size -or ([BitConverter]::ToString($hash.ComputeHash($file))).Replace('-','') -ne $Digest) { throw 'Selected file changed.' }
        $total = [int]($script:Size / $script:Chunk)
        # Publish the LP metadata in the first chunk last, after the data extents.
        for ($i = 1; $i -le $total; $i++) {
            $offset = [long]($i % $total) * $script:Chunk
            $file.Position = $offset
            $read = 0
            while ($read -lt $script:Chunk) {
                $count = $file.Read($buffer,$read,$script:Chunk-$read)
                if ($count -le 0) { throw 'Input ended early.' }
                $read += $count
            }
            [IO.File]::WriteAllBytes($temp,$buffer)
            $partHash = ([BitConverter]::ToString($hash.ComputeHash($buffer))).Replace('-','').ToLowerInvariant()
            $null = Invoke-RecoveryAdb @('-s',$script:Serial,'push',$temp,$remote)
            if ((Invoke-RecoveryShell "stat -c %s $remote") -ne [string]$script:Chunk -or (Invoke-RecoveryShell "sha256sum $remote") -notmatch ('^'+$partHash+'\s')) { throw 'Transfer verification failed. Stay in recovery.' }
            $seek = [long]($offset / $script:Block)
            $count = [int]($script:Chunk / $script:Block)
            $null = Invoke-RecoveryShell "dd if=$remote of=$script:Super bs=$script:Block seek=$seek count=$count && sync"
            if ($i % 10 -eq 0 -or $i -eq 1) { Write-Host "Verified transfer and wrote chunk $i of $total" }
        }
    } finally {
        $file.Dispose()
        $hash.Dispose()
        if (Test-Path -LiteralPath $temp) { [IO.File]::Delete($temp) }
    }
    Write-Host 'Verifying all 8000 MiB by reading the phone back.'
    if ((Get-PartitionDigest 'super') -ne $Digest) { throw 'Readback mismatch. Stay in recovery and restore the saved super.' }
    $null = Invoke-RecoveryShell "rm -f $remote"
    Write-Host 'SUCCESS. Complete super readback verified. No reboot or data wipe requested.'
}
function Invoke-Installer {
    Read-Package
    if ($Mode -eq 'Offline') { Write-Host 'Offline verification complete. No ADB process started.'; return }
    Test-Recovery
    if ($Mode -eq 'Check') { Write-Host 'Recovery preflight complete. No changes made.'; return }
    if ($Mode -eq 'Install') {
        $wanted = $script:Info.super.sha256
        $confirm = 'INSTALL RMX2121CN'
    } else {
        $saved = Read-Rollback
        $wanted = $saved.sha256
        $confirm = 'RESTORE RMX2121CN'
    }
    Write-Host 'Experimental ROM. Back up personal data separately. Switching Android systems can make existing data unreadable.' -ForegroundColor Yellow
    Write-Host 'Only super will be replaced. A power failure can leave the device unbootable. Keep USB connected.'
    if ((Read-Host "Type $confirm to continue") -cne $confirm) { throw 'Cancelled before writing.' }
    Dismount-Super
    $before = Get-PartitionDigest 'super'
    if ($before -eq $wanted) { Write-Host 'The selected image is already present.'; return }
    if ($Mode -eq 'Install') { Save-Super $before }
    Test-Recovery
    if (@(Get-SuperMounts).Count -or (Get-PartitionDigest 'super') -ne $before) { throw 'Device state changed. Stopping.' }
    Write-Super $wanted
}
try {
    Write-Host 'PixelOS 17 ALPHA1 | RMX2121CN | Linux 4.14.186+ | UNTESTED ON HARDWARE'
    Invoke-Installer
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if ($Mode -in @('Install','Rollback')) { Write-Host 'If writing started, remain in OrangeFox. Keep the verified backup folder. Do not boot Android after an interrupted write.' }
    exit 1
}
