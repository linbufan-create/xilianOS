#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Use a fresh isolated -r root on an idle, already staged XilianOS session.
# No reboot, persistent storage operation, cwd change or resident replacement.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port, [switch]$Gzip,
      [switch]$Tools, [switch]$Dependencies)
if ($Dependencies -and ($Tools -or $Gzip)) { throw 'Use -Dependencies on its own.' }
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

# Two fresh fixtures leave both input packages intact until cleanup. All
# package operations use the first root. The second holds only the app tar.
function Test-XosDependencies {
  $other = [guid]::NewGuid().ToString('N').Substring(0,8)
  $second = "/ram/t$other"
  $need = "error: motd requires motd-data>=1.9`r`n" +
          "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1"
  $install = "-U --noconfirm -r $base"
  $remove = "-R --noconfirm -r $base"
  $firstReady = $secondReady = $dataInstalled = $appInstalled = $false
  try {
    Test-XosGuest $provider "init $token" "Archive ready`r`nExit 0"
    $firstReady = $true
    Test-XosGuest $consumer "init $other" "Archive ready`r`nExit 0"
    $secondReady = $true
    Test-XosGuest $pm "-T -r $base motd-data>=1.9" "motd-data>=1.9`r`nExit 127"
    Test-XosGuest $pm "$install $second/a" $need
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm "$install $base/a" "installed motd-data 1.10-1`r`nExit 0"
    $dataInstalled = $true
    Test-XosGuest $pm "-T -r $base motd-data>=1.9" "Exit 0"
    Test-XosGuest $pm "-T -r $base motd-data>=1.11" "motd-data>=1.11`r`nExit 127"
    Test-XosGuest $pm "$install $second/a" "installed motd 1.0-1`r`nExit 0"
    $appInstalled = $true
    Test-XosGuest $pm "-Q -r $base" "motd 1.0-1`r`nmotd-data 1.10-1`r`nExit 0"
    Test-XosGuest $pm "-T -r $base motd motd-data=1.10" "Exit 0"
    Test-XosGuest $pm "$remove motd-data" $need
    Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
    Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
    Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
    $appInstalled = $false
    Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
    $dataInstalled = $false
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosShell "ls $base/db/local" @('(empty)')
  } finally {
    if ($appInstalled) {
      Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
    }
    if ($dataInstalled) {
      Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
    }
    if ($secondReady) { Test-XosGuest $consumer "clean $other" "Fixture removed`r`nExit 0" }
    if ($firstReady) { Test-XosGuest $provider "clean $token" "Fixture removed`r`nExit 0" }
  }
  Test-XosShell "ls $second" @('Not found')
  Test-XosShell "ls $base" @('Not found')
}

$options = @()
$guests = @($pm, $carrier, $verifier)
if ($Dependencies) {
  $options += '--motd'
  $provider = "$root/build/pm_motd_data.elf"
  $consumer = "$root/build/pm_motd_gzip.elf"
  $checkApp = "$root/build/pm_motd.elf"
  $guests = @($pm, $provider, $consumer, $checkApp)
}
if ($Tools) { $options += '--tools' }
& python -B "$root/scripts/pacman_demo.py" @options
if ($LASTEXITCODE) { throw 'Demo build failed' }
& python -B "$root/scripts/build_pacman.py"
if ($LASTEXITCODE) { throw 'Pacman build failed' }
$hashes = @{}
foreach ($file in $guests | Select-Object -Unique) {
  $hashes[$file] = (Get-FileHash -LiteralPath $file).Hash
  Write-Output "$file SHA256 $($hashes[$file])"
}
$status = @(Invoke-XosShell @('ui status'))
if ($status.Count -ne 2 -or $status[0] -cne 'ui status' -or
    $status[1] -cnotin @('UI Shell', $homeView)) { throw 'Expected idle shell or HD Files home' }
if ($Dependencies) {
  try {
    Test-XosShell 'cat /ram/pm.conf' @('[options]')
    Test-XosDependencies
  } finally {
    if ($status[1] -ceq $homeView) { Test-XosShell 'gui' @($homeView) }
    Test-XosShell 'ui status' @($status[1])
  }
  Write-Output 'XILIANOS LIVE PACMAN DEPENDENCIES PASS'
  return
}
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
