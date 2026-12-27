#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Use a fresh isolated -r root on an idle, already staged XilianOS session.
# No reboot, persistent storage operation, cwd change or resident replacement.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port, [switch]$Gzip)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$pm = "$root/build/pacman.elf"
$verifier = "$root/build/pm_deliver.elf"
$carrier = if ($Gzip) { "$root/build/pm_deliver_gzip.elf" } else { $verifier }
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

& python -B "$root/scripts/pacman_demo.py"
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
$remove = "-R --noconfirm -r $base machine"
try {
  Test-XosShell 'cat /ram/pm.conf' @('[options]')
  Test-XosGuest $carrier "init $token" "Archive ready`r`nExit 0"
  $created = $true
  $add = "-U --noconfirm -r $base $base/a"
  Test-XosGuest $pm $add "installed machine 1.0-1`r`nExit 0"
  $installed = $true
  Test-XosGuest $pm $add "error: '$base/a': duplicate target`r`nExit 1"
  Test-XosGuest $pm "-Q -r $base" "machine 1.0-1`r`nExit 0"
  Test-XosGuest $pm "-Ql -r $base machine" "machine $base/bin/machine`r`nExit 0"
  Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
  Test-XosGuest $pm "-Qk -r $base machine" "machine: 1 total file, 0 missing files`r`nExit 0"
  Test-XosGuest $pm "-Qqk -r $base machine" "Exit 0"
  Test-XosShell "linux $base/bin/machine -m" @('i386','Exit 0')
  Test-XosGuest $pm $remove "removed machine 1.0-1`r`nExit 0"
  $installed = $false
  Test-XosGuest $pm "-Q -r $base machine" "error: package `"machine`" not found`r`nExit 1"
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
      Test-XosGuest $pm $remove "removed machine 1.0-1`r`nExit 0"
    }
    if ($created) { Test-XosGuest $carrier "clean $token" "Fixture removed`r`nExit 0" }
  } finally {
    if ($status[1] -ceq $homeView) { Test-XosShell 'gui' @($homeView) }
    Test-XosShell 'ui status' @($status[1])
  }
}
if ($Gzip) { Write-Output 'XILIANOS LIVE PACMAN GZIP PASS' }
Write-Output 'XILIANOS LIVE PACMAN TRANSACTION PASS'
