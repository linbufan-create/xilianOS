#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Run against an idle desktop or shell. The supplied raw .bin is the operator's
# record of the running image. The UART cannot read back the kernel itself.
param(
  [Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port,
  [Parameter(Mandatory)][string]$KernelPath,
  [string]$ElfPath = "$PSScriptRoot/../build/ABI.ELF",
  [switch]$Uart,
  [switch]$DirFd,
  [switch]$LegacyDirFd,
  [switch]$Fchdir,
  [switch]$LegacyFchdir,
  [switch]$Access,
  [switch]$LegacyAccess,
  [switch]$Umask,
  [switch]$LegacyUmask,
  [switch]$Chmod,
  [switch]$LegacyChmod,
  [switch]$Positioned,
  [switch]$LegacyPositioned
)
if ($LegacyPositioned -and !$Positioned) { throw 'Use -LegacyPositioned only with -Positioned.' }
if ($Positioned -and !$Uart) { throw 'Use -Positioned with -Uart.' }
if ($LegacyChmod -and !$Chmod) { throw 'Use -LegacyChmod only with -Chmod.' }
if ($Chmod -and !$Uart) { throw 'Use -Chmod with -Uart.' }
if ($LegacyUmask -and !$Umask) { throw 'Use -LegacyUmask only with -Umask.' }
if ($Umask -and !$Uart) { throw 'Use -Umask with -Uart.' }
if ($LegacyAccess -and !$Access) { throw 'Use -LegacyAccess only with -Access.' }
if ($Access -and !$Uart) { throw 'Use -Access with -Uart.' }
if ($LegacyFchdir -and !$Fchdir) { throw 'Use -LegacyFchdir only with -Fchdir.' }
if ($Fchdir -and !$Uart) { throw 'Use -Fchdir with -Uart.' }
if ($LegacyDirFd -and !$DirFd) { throw 'Use -LegacyDirFd only with -DirFd.' }
if ($DirFd -and !$Uart) { throw 'Use -DirFd with -Uart.' }
$ErrorActionPreference = 'Stop'
# The probe deliberately returns nonzero exit codes.
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$ok = 'i386 stack envp auxv regs errno OK'
$homeView = 'UI GUI Home Files [HD]'

function Assert-XosTranscript([string[]]$Actual, [string[]]$Expected) {
  if ($Actual.Count -ne $Expected.Count -or
      ![string]::Equals(($Actual -join "`n"), ($Expected -join "`n"), [StringComparison]::Ordinal)) {
    throw "Expected [$($Expected -join ', ')], got [$($Actual -join ', ')]"
  }
}

function Invoke-XosLive([string[]]$Commands) {
  $lines = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -lt 3) { throw "Board session failed on $Port" }
  Assert-XosTranscript $lines[0..1] @(
    'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM',
    'Type help for commands. Ctrl+C detaches.'
  )
  return $lines[2..($lines.Count - 1)]
}

function Test-XosLinux([string[]]$Words, [int]$Code) {
  $lines = @(& wsl.exe -d Ubuntu --cd $root --exec env -i LANG=C HOME=/ PATH=/ram:/sd $guest @Words)
  if ($LASTEXITCODE -ne $Code) {
    throw "WSL Ubuntu returned $LASTEXITCODE instead of $Code. Check WSL and Linux i386 support."
  }
  if ($Code -eq 37) { Assert-XosTranscript $lines @($ok) }
  elseif ($lines.Count) { throw "Unexpected Linux negative-control output: $lines" }
  Write-Output "Linux i386 $Words -> exit $Code"
}

function Test-XosTransfer([string]$File, [string]$Parameters, [string]$Expected) {
  $result = & "$root/scripts/run_elf.ps1" -Port $Port -File $File -Arguments $Parameters
  if ($result -cne $Expected) { throw "Unexpected serial guest response [$result]" }
  Write-Output $result
}

function Test-XosDirectoryProbe([ValidateSet('dirfd','fchdir','access','umask','chmod','positioned')][string]$Kind, [bool]$Legacy) {
  $source = switch ($Kind) {
    'dirfd'  { 'linux_at.c' }
    'fchdir' { 'linux_chdir.c' }
    'access' { 'linux_access.c' }
    'umask'  { 'linux_umask.c' }
    'chmod'  { 'linux_chmod.c' }
    'positioned' { 'linux_positioned.c' }
  }
  $label = $Kind.ToUpperInvariant()
  # One fresh executable for both runtimes. A partial implementation
  # or a different error must not satisfy the legacy control.
  $id = [guid]::NewGuid().ToString('N')
  $name = "./build/live_$($Kind)_$id.elf"
  $file = Join-Path $root $name
  $base = "/ram/at" + $id.Substring(0,8)
  $referenceCode = @"
from pathlib import Path
import subprocess, sys, tempfile
with tempfile.TemporaryDirectory(prefix="xos-at-") as folder:
    # Match the XilianOS Linux launch mask regardless of the host shell.
    subprocess.run([sys.argv[1], folder], check=True, timeout=10, umask=0o022)
    if list(Path(folder).iterdir()):
        raise SystemExit("Linux reference left files")
"@
  try {
    $null = & "$root/scripts/build_app.ps1" -LinuxAbi -Source "$root/tests/$source" -Output $file
    $hash = (Get-FileHash -LiteralPath $file).Hash
    $lines = @(& wsl.exe -d Ubuntu --cd $root --exec python3 -B -c $referenceCode $name)
    if ($LASTEXITCODE) { throw "WSL $Kind reference returned $LASTEXITCODE" }
    Assert-XosTranscript $lines @("i386 $Kind OK")
    if ((Get-FileHash -LiteralPath $file).Hash -cne $hash) { throw "$Kind probe changed" }
    Write-Output "Linux $Kind reference OK SHA256 $hash"
    # A failed exclusive mkdir never authorizes removing an existing path.
    Assert-XosTranscript @(Invoke-XosLive @("mkdir $base")) @("mkdir $base",'OK')
    try {
      $expect = if ($Legacy) { "i386 $Kind ENOSYS`r`nExit 77" } else { "i386 $Kind OK`r`nExit 0" }
      Test-XosTransfer $file $base $expect
      Assert-XosTranscript @(Invoke-XosLive @("ls $base")) @("ls $base",'(empty)')
    } finally {
      # Never remove contents on failure. Any nonempty directory remains
      # available for inspection and makes the check fail.
      Assert-XosTranscript @(Invoke-XosLive @("rmdir $base","ls $base")) @(
        "rmdir $base",'OK',"ls $base",'Not found')
    }
    if ($Legacy) { Write-Output "XILIANOS LIVE $label LEGACY ENOSYS PASS" }
    else { Write-Output "XILIANOS LIVE $label PASS" }
  } finally {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
}

function Test-XosLarge {
  $name = "./build/live_large_$([guid]::NewGuid().ToString('N')).elf"
  $file = Join-Path $root $name
  try {
    $null = & "$root/scripts/build_app.ps1" -LinuxAbi -Source "$root/tests/linux_large.s" -Output $file
    $blob = [IO.File]::ReadAllBytes($file)
    $text = 'i386 high segment OK'
    if ([Text.Encoding]::Latin1.GetString($blob).IndexOf($text, [StringComparison]::Ordinal) -le 131072) {
      throw 'Probe data is not beyond the original staging region.'
    }
    $lines = @(& wsl.exe -d Ubuntu --cd $root --exec env -i LANG=C $name)
    if ($LASTEXITCODE) { throw "WSL large ELF returned $LASTEXITCODE" }
    Assert-XosTranscript $lines @($text)
    Write-Output "Large ELF $($blob.Length) bytes SHA256 $((Get-FileHash -LiteralPath $file).Hash)"
    Test-XosTransfer $file '' "$text`r`nExit 0"
  } finally {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
}

if (!(Get-Command wsl.exe -CommandType Application -ErrorAction SilentlyContinue)) {
  throw 'This comparison requires WSL Ubuntu with i386 execution support.'
}
$kernel = [IO.File]::ReadAllBytes((Get-Item -LiteralPath $KernelPath).FullName)
$elf = [IO.File]::ReadAllBytes((Get-Item -LiteralPath $ElfPath).FullName)
if (!$elf.Length -or $kernel.Length -le $elf.Length -or
    [Text.Encoding]::ASCII.GetString($kernel,0,4) -ceq 'XOS1') {
  throw 'Supply the raw XilianOS.bin and its standalone ABI.ELF.'
}
# Latin1 maps each byte to one character. Ordinal search preserves NULs and offsets.
$haystack = [Text.Encoding]::Latin1.GetString($kernel)
$needle = [Text.Encoding]::Latin1.GetString($elf)
$offset = $haystack.IndexOf($needle, [StringComparison]::Ordinal)
if ($offset -lt 0 -or $offset -ne $haystack.LastIndexOf($needle, [StringComparison]::Ordinal)) {
  throw 'Expected exactly one byte-identical ABI.ELF inside the supplied kernel.'
}
Write-Output "Local kernel SHA256 $([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($kernel)))"
Write-Output "ELF SHA256 $([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($elf))) at offset $offset"

# Only execute a fresh build of the repository's tests/linux_entry.s in WSL.
$guest = "./build/live_abi_$([guid]::NewGuid().ToString('N')).elf"
$reference = Join-Path $root $guest
try {
  $null = & "$root/scripts/build_app.ps1" -LinuxAbi -Output $reference
  $rebuilt = [Text.Encoding]::Latin1.GetString([IO.File]::ReadAllBytes($reference))
  if (![string]::Equals($needle, $rebuilt, [StringComparison]::Ordinal)) {
    throw 'ABI.ELF differs from the current Linux probe. Check the toolchain and checkout.'
  }
  Test-XosLinux @('alpha','two words') 37
  Test-XosLinux @('wrong') 11
  Test-XosLinux @() 37
} finally {
  if (Test-Path -LiteralPath $reference) { Remove-Item -LiteralPath $reference }
}

$start = @(Invoke-XosLive @('ui status'))
if ($start.Count -ne 2 -or $start[0] -cne 'ui status' -or
    $start[1] -cnotin @('UI Shell', $homeView)) {
  throw "Expected an idle Shell or HD Files home screen. Got $start"
}
$commands = @('linux :abi alpha "two words"', 'linux :abi wrong', 'linux :abi')
try {
  $result = @(Invoke-XosLive $commands)
  Assert-XosTranscript $result @(
    $commands[0], $ok, 'Exit 37',
    $commands[1], 'Exit 11',
    $commands[2], $ok, 'Exit 37'
  )
  Write-Output $result
  if ($Uart) {
    Test-XosTransfer $ElfPath 'alpha "two words"' "$ok`r`nExit 37"
    Test-XosTransfer $ElfPath 'wrong' 'Exit 11'
    Test-XosLarge
    if ($DirFd) { Test-XosDirectoryProbe 'dirfd' $LegacyDirFd.IsPresent }
    if ($Fchdir) { Test-XosDirectoryProbe 'fchdir' $LegacyFchdir.IsPresent }
    if ($Access) { Test-XosDirectoryProbe 'access' $LegacyAccess.IsPresent }
    if ($Umask) { Test-XosDirectoryProbe 'umask' $LegacyUmask.IsPresent }
    if ($Chmod) { Test-XosDirectoryProbe 'chmod' $LegacyChmod.IsPresent }
    if ($Positioned) { Test-XosDirectoryProbe 'positioned' $LegacyPositioned.IsPresent }
    Test-XosTransfer $ElfPath '' "$ok`r`nExit 37"
    Write-Output 'XILIANOS LIVE UART ELF PASS'
  }
} finally {
  if ($start[1] -ceq $homeView) {
    $end = @(Invoke-XosLive @('gui','ui status'))
    Assert-XosTranscript $end @('gui',$homeView,'ui status',$homeView)
  } else {
    $end = @(Invoke-XosLive @('ui status'))
    Assert-XosTranscript $end @('ui status','UI Shell')
  }
}
Write-Output "Final view $($end[-1])"
Write-Output 'XILIANOS LIVE I386 ABI PASS'
