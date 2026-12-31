#requires -Version 5.1
# Standalone, no adb.exe, no device and no admin rights.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$path = Join-Path $PSScriptRoot '..\tools\Flash.template.ps1'
$errors = $null
$tokens = $null
$ast = [Management.Automation.Language.Parser]::ParseFile((Resolve-Path $path).Path,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
foreach ($function in $ast.FindAll({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst]},$false)) {
    if ($function.Name -notin @('Read-Package','Start-RecoveryProcess','Invoke-RecoveryAdb')) { . ([scriptblock]::Create($function.Extent.Text)) }
}
$script:Root = Join-Path ([IO.Path]::GetTempPath()) ('pixel-test-' + [guid]::NewGuid().ToString('N'))
$null = [IO.Directory]::CreateDirectory((Join-Path $script:Root 'images'))
$script:Serial = ''
$script:Block = 512
$script:Chunk = 4096
$script:Size = 16384
$script:Super = '/dev/block/by-name/super'
$script:Disk = New-Object byte[] $script:Size
$before = New-Object byte[] $script:Size
$after = New-Object byte[] $script:Size
$rand = [Random]::new(11)
$rand.NextBytes($before)
$rand.NextBytes($after)
[Array]::Copy($before,$script:Disk,$script:Size)
$file = Join-Path $script:Root 'images\super.img'
[IO.File]::WriteAllBytes($file,$after)
$valid = 'a' * 64
$req = @{}
foreach ($name in @('boot','vbmeta','vbmeta_vendor','vbmeta_system','dtbo','recovery')) { $req[$name] = @{bytes=4096;allowed=@($valid)} }
$script:Info = @{super=@{sha256=(Get-FileDigest $file);bytes=$script:Size};required=$req}
$script:Writes = @()
$script:Fault = ''
$script:Sent = $null
$script:Checks = 0
$script:Calls = 0
function Read-Package {}
function Get-MockDigest([byte[]]$Data) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Data))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}
function Read-Host([string]$Message) {
    if ($script:Fault -eq 'cancel') { return 'cancel' }
    if ($Message -like '*INSTALL*') { return 'INSTALL RMX2121CN' }
    return 'RESTORE RMX2121CN'
}
function Start-RecoveryProcess([string[]]$Parameters) {
    if ($Parameters[2] -ne 'exec-out' -or $Parameters[3] -ne 'cat /dev/block/by-name/super') { throw 'Unexpected binary request' }
    $simulated = [IO.MemoryStream]::new()
    $simulated.Write($script:Disk,0,$script:Size)
    if ($script:Fault -eq 'short') { $simulated.SetLength(7) }
    $simulated.Position = 0
    $proc = [pscustomobject]@{ StandardOutput=[IO.StreamReader]::new($simulated); StandardError=[IO.StreamReader]::new([IO.MemoryStream]::new()); ExitCode=0 }
    $proc | Add-Member -MemberType ScriptMethod -Name WaitForExit -Value { return $true }
    $proc | Add-Member -MemberType ScriptMethod -Name Dispose -Value { $this.StandardOutput.Dispose(); $this.StandardError.Dispose() }
    return $proc
}
function Invoke-RecoveryAdb([string[]]$Parameters) {
    $script:Calls++
    if ($Parameters[0] -eq 'devices') {
        if ($script:Fault -eq 'multiple') { return "List of devices attached`nMOCK`trecovery`nMOCK2`tdevice" }
        if ($script:Fault -eq 'none') { return 'List of devices attached' }
        if ($script:Fault -eq 'swapped') { return "List of devices attached`nNEW`trecovery" }
        return "List of devices attached`nMOCK`trecovery"
    }
    if ($Parameters[2] -eq 'push') {
        $script:Sent = [IO.File]::ReadAllBytes($Parameters[3])
        if ($script:Fault -eq 'transfer') { $script:Sent[0] = $script:Sent[0] -bxor 1 }
        return 'OK'
    }
    $command = $Parameters[3]
    switch -Regex ($command) {
        '^getprop ro.bootmode' { if ($script:Fault -eq 'android') {return 'normal'}; return 'recovery' }
        '^getprop ro.twrp.version' { if ($script:Fault -eq 'android') {return ''}; return '3.7' }
        '^getprop ro.product.device' { if ($script:Fault -eq 'product') {return 'OTHER'}; return 'RMX2121' }
        '^id$' { if ($script:Fault -eq 'user') {return 'uid=2000(shell)'}; return 'uid=0(root)' }
        '^blockdev .*?/super$' { if ($script:Fault -eq 'size') {return '99'}; return [string]$script:Size }
        '^blockdev ' {return '4096'}
        '^sha256sum /dev/block/by-name/super$' {return (Get-MockDigest $script:Disk) + '  image'}
        '^sha256sum /dev/block/by-name/(\w+)$' { if ($script:Fault -eq $Matches[1]) {return ('b'*64)+'  image'}; return $valid+'  image' }
        '^cat /proc/mounts' {
            if ($script:Fault -eq 'mounted') {return "proc /proc proc rw 0 0`n/dev/block/dm-1 /vendor erofs ro 0 0"}
            if ($script:Fault -eq 'unknown') {return "proc /proc proc rw 0 0`n/dev/block/dm-1 /private ext4 ro 0 0"}
            return 'proc /proc proc rw 0 0'
        }
        '^umount /vendor$' {return ''}
        '^stat -c %s ' {return [string]$script:Sent.Length}
        '^sha256sum /tmp/' {return (Get-MockDigest $script:Sent)+'  staged'}
        '^dd if=/tmp/\S+ of=/dev/block/by-name/super bs=(\d+) seek=(\d+) count=(\d+) && sync$' {
            if ($script:Fault -eq 'interrupt' -and $script:Writes.Count -eq 1) {throw 'Simulated cable loss'}
            $start = [int]$Matches[1]*[int]$Matches[2]
            $count = [int]$Matches[1]*[int]$Matches[3]
            if (-not (Test-Path -LiteralPath (Join-Path $script:Root 'backup\verified.json'))) {throw 'No verified backup'}
            [Array]::Copy($script:Sent,0,$script:Disk,$start,$count)
            $script:Writes += $start
            if ($script:Fault -eq 'readback' -and $start -eq 0) { $script:Disk[0] = $script:Disk[0] -bxor 1 }
            return ''
        }
        '^rm -f /tmp/pixelos-rmx2121cn-super.tmp$' {return ''}
        default {throw "Unexpected mock command $command"}
    }
}
function Confirm-Condition([bool]$Ok,[string]$What) {
    if (-not $Ok) {throw $What}
    $script:Checks++
}
function Assert-Refused([string]$Which,[string]$ErrorRegex) {
    $script:Fault = $Which
    $reason = ''
    try { Invoke-Installer } catch { $reason = $_.Exception.Message }
    Confirm-Condition ($reason -match $ErrorRegex) "Expected failure for $Which, received [$reason]"
    $script:Fault = ''
}
$Mode='Offline'
Invoke-Installer
Confirm-Condition ($script:Calls -eq 0) 'Offline mode started ADB'
$Mode='Check'
Invoke-Installer
Confirm-Condition ($script:Writes.Count -eq 0) 'Check mode wrote data'
$Mode='Install'
foreach ($bad in @('none','multiple')) { Assert-Refused $bad 'exactly one' }
Assert-Refused 'swapped' 'device changed'
Assert-Refused 'android' 'Boot OrangeFox'
Assert-Refused 'user' 'root shell'
Assert-Refused 'product' 'Wrong product'
Assert-Refused 'size' 'super size'
foreach ($bad in $req.Keys) { Assert-Refused $bad "Unrecognized $bad" }
Assert-Refused 'cancel' 'Cancelled'
Assert-Refused 'mounted' 'still mounted'
Assert-Refused 'unknown' 'Unknown active'
Assert-Refused 'short' 'Incomplete backup'
Assert-Refused 'transfer' 'Transfer verification'
Confirm-Condition ($script:Writes.Count -eq 0) 'Negative preflight wrote to disk'
Assert-Refused 'interrupt' 'Simulated cable loss'
Confirm-Condition ($script:Writes.Count -eq 1) 'Continued writing after failure'
Assert-Refused '' 'Existing backup differs'
$Mode='Rollback'
Invoke-Installer
Confirm-Condition ((Get-MockDigest $script:Disk) -eq (Get-MockDigest $before)) 'Incorrect rollback after failed write'
$Mode='Install'
Assert-Refused 'readback' 'Readback mismatch'
$Mode='Rollback'
Invoke-Installer
$Mode='Install'
$script:Writes=@()
Invoke-Installer
Confirm-Condition (($script:Writes -join ',') -eq '4096,8192,12288,0') 'Offset order'
Confirm-Condition ((Get-MockDigest $script:Disk) -eq (Get-MockDigest $after)) 'Incomplete install'
$Mode='Rollback'
Invoke-Installer
Confirm-Condition ((Get-MockDigest $script:Disk) -eq (Get-MockDigest $before)) 'Rollback differs'
[IO.File]::WriteAllBytes((Join-Path $script:Root 'backup\previous-super.img'),$after)
Assert-Refused '' 'Checksum mismatch'
Write-Host "HOST_TESTS_OK $script:Checks"
