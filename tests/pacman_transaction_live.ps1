#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Use a fresh isolated -r root on an idle, already staged XilianOS session.
# No reboot, persistent storage operation, cwd change or resident replacement.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port, [switch]$Gzip, [switch]$Tools)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$pm = "$root/build/pacman.elf"
$stem = if ($Tools) { 'pm_tools' } else { 'pm_deliver' }
$package = if ($Tools) { 'xostools' } else { 'machine' }
$members = if ($Tools) { @('echo', 'id', 'uname', 'wc') } else { 'machine' }
$verifier = "$root/build/$stem.elf"
$carrier = if ($Gzip) { "$root/build/${stem}_gzip.elf" } else { $verifier }
$token = [guid]::NewGuid().ToString('N').Substring(0,8)
$base = "/ram/t$token"
$homeView = 'UI GUI Home Files [HD]'

function Invoke-XosShell([string[]]$Commands) {
  $lines = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -lt 4 -or
      $lines[0] -cne 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM' -or
      $lines[1] -cne 'Type help for commands. Ctrl+C detaches.') {
    throw 'Expected an idle XilianOS shell.'
  }
  return $lines[2..($lines.Count-1)]
}

function Test-XosShell([string]$Command, [string[]]$Expected) {
  $reply = @(Invoke-XosShell @($Command))
  Write-Output $reply
  if (($reply -join "`n") -cne ((@($Command) + $Expected) -join "`n")) {
    throw "Unexpected shell output for $Command"
  }
}

function Test-XosGuest([string]$File, [string]$Words, [string]$Expected) {
  if ((Get-FileHash -LiteralPath $File).Hash -cne $hashes[$File]) {
    throw "Guest changed: $File"
  }
  Write-Output "$([IO.Path]::GetFileName($File)) $Words"
  $reply = & "$root/scripts/run_elf.ps1" -Port $Port -File $File -Arguments $Words
  Write-Output $reply
  if ($reply -cne $Expected) { throw "Guest reply differs from [$Expected]" }
}

$options = @()
if ($Tools) { $options += '--tools' }
& python -B "$root/scripts/pacman_demo.py" @options
if ($LASTEXITCODE) { throw 'Demo build failed' }
& python -B "$root/scripts/build_pacman.py"
if ($LASTEXITCODE) { throw 'Pacman build failed' }
$hashes = @{}
foreach ($file in @($pm, $carrier, $verifier) | Select-Object -Unique) {
  $hashes[$file] = (Get-FileHash -LiteralPath $file).Hash
  Write-Output "$file SHA256 $($hashes[$file])"
}
$status = @(Invoke-XosShell @('ui status'))
if ($status.Count -ne 2 -or $status[0] -cne 'ui status' -or
    $status[1] -cnotin @('UI Shell', $homeView)) { throw 'Expected idle shell or HD Files home' }
$created = $false
$installed = $false
$remove = "-R --noconfirm -r $base $package"
try {
  Test-XosShell 'cat /ram/pm.conf' @('[options]')
  Test-XosGuest $carrier "init $token" "Archive ready`r`nExit 0"
  $created = $true
  $add = "-U --noconfirm -r $base $base/a"
  Test-XosGuest $pm $add "installed $package 1.0-1`r`nExit 0"
  $installed = $true
  Test-XosGuest $pm $add "error: '$base/a': duplicate target`r`nExit 1"
  Test-XosGuest $pm "-Q -r $base" "$package 1.0-1`r`nExit 0"
  $listing = @($members | ForEach-Object { "$package $base/bin/$_" })
  Test-XosGuest $pm "-Ql -r $base $package" (($listing + 'Exit 0') -join "`r`n")
  Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
  $summary = if ($Tools) { '4 total files' } else { '1 total file' }
  Test-XosGuest $pm "-Qk -r $base $package" "${package}: $summary, 0 missing files`r`nExit 0"
  Test-XosGuest $pm "-Qqk -r $base $package" "Exit 0"
  if ($Tools) {
    $archive = "$root/build/xostools-1.0-1-i386.pkg.tar"
    if ($Gzip) { $archive += '.gz' }
    $bytes = (Get-Item -LiteralPath $archive).Length
    Test-XosShell "linux $base/bin/echo Tang Nano 20K" @('Tang Nano 20K','Exit 0')
    Test-XosShell "linux $base/bin/id" @('uid=1000 gid=1000','Exit 0')
    Test-XosShell "linux $base/bin/uname -m" @('i386','Exit 0')
    Test-XosShell "linux $base/bin/wc -c $base/a" @("$bytes $base/a",'Exit 0')
  } else {
    Test-XosShell "linux $base/bin/machine -m" @('i386','Exit 0')
  }
  Test-XosGuest $pm $remove "removed $package 1.0-1`r`nExit 0"
  $installed = $false
  Test-XosGuest $pm "-Q -r $base $package" "error: package `"$package`" not found`r`nExit 1"
  Test-XosShell "ls $base/bin" @('(empty)')
  Test-XosShell "ls $base/db/local" @('(empty)')
  Test-XosGuest $carrier "clean $token" "Fixture removed`r`nExit 0"
  $created = $false
  Test-XosShell "ls $base" @('Not found')
} finally {
  try {
    # Only act on state this run created and positively acknowledged.
    if ($installed) {
      Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm $remove "removed $package 1.0-1`r`nExit 0"
    }
    if ($created) { Test-XosGuest $carrier "clean $token" "Fixture removed`r`nExit 0" }
  } finally {
    if ($status[1] -ceq $homeView) { Test-XosShell 'gui' @($homeView) }
    Test-XosShell 'ui status' @($status[1])
  }
}
if ($Tools) { Write-Output 'XILIANOS LIVE PACMAN MULTI-FILE PASS' }
if ($Gzip) { Write-Output 'XILIANOS LIVE PACMAN GZIP PASS' }
Write-Output 'XILIANOS LIVE PACMAN TRANSACTION PASS'
