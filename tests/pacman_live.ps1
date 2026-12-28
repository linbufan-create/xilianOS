#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Use a randomly named RAMFS directory. No reset or boot media operations.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port,
      [switch]$Resident, [switch]$UartClient)
if ($UartClient -and !$Resident) { throw 'Use -UartClient with -Resident.' }
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$pm = "$root/build/pacman.elf"
$fixture = "$root/build/pm_fixture.elf"
$token = [guid]::NewGuid().ToString('N').Substring(0,8)
$db = "/ram/p$token"
$view = 'UI GUI Home Files [HD]'

function Get-XosView([string[]]$Commands) {
  $lines = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -ne (2 + 2 * $Commands.Count) -or
      $lines[-2] -cne 'ui status') {
    throw "Unexpected XilianOS session on $Port"
  }
  return $lines[-1]
}

function Test-XosGuest([string]$File, [string]$Parameters, [string]$Expected) {
  if ((Get-FileHash -LiteralPath $File).Hash -cne $hashes[$File]) {
    throw "Guest changed during test: $File"
  }
  Write-Output "$([IO.Path]::GetFileName($File)) $Parameters"
  $reply = & "$root/scripts/run_elf.ps1" -Port $Port -File $File -Arguments $Parameters
  if ($reply -cne $Expected) { throw "Expected [$Expected], got [$reply]" }
  Write-Output $reply
}

if (!$Resident -or $UartClient) {
  & python -B "$root/scripts/build_pacman.py"
  if ($LASTEXITCODE) { throw 'pacman build failed' }
}
if ($Resident) {
  # Query the existing trusted bootstrap. The optional second client runs
  # from the UART ELF staging area and never replaces the installed client.
  $start = Get-XosView @('ui status')
  if ($start -cnotin @('UI Shell', $view)) { throw 'Expected idle shell or HD Files home' }
  try {
    $queries = @('pacman -Q pacman', 'pacman -Qq pacman', 'pacman -Ql pacman',
                 'pacman -Qql pacman', 'linux /ram/bin/pacman -Q pacman')
    $expected = @(
      $queries[0], 'pacman 3.5.4-1', 'Exit 0',
      $queries[1], 'pacman', 'Exit 0',
      $queries[2], 'pacman /ram/bin/pacman', 'pacman /ram/pm.conf', 'Exit 0',
      $queries[3], '/ram/bin/pacman', '/ram/pm.conf', 'Exit 0',
      $queries[4], 'pacman 3.5.4-1', 'Exit 0'
    )
    $lines = @($queries | & pwsh -NoProfile -File $boot -Port $Port -Attach)
    if ($LASTEXITCODE -or $lines.Count -ne 2 + $expected.Count) { throw 'Incomplete pacman replies' }
    for ($i = 0; $i -lt $expected.Count; ++$i) {
      if ($lines[$i+2] -cne $expected[$i]) { throw "Unexpected reply to resident query at line $i" }
      Write-Output $lines[$i+2]
    }
    if ($UartClient) {
      $hashes = @{}
      $hashes[$pm] = (Get-FileHash -LiteralPath $pm).Hash
      Write-Output "$pm SHA256 $($hashes[$pm])"
      Test-XosGuest $pm '-Q pacman' "pacman 3.5.4-1`r`nExit 0"
      Test-XosGuest $pm '-Qql pacman' "/ram/bin/pacman`r`n/ram/pm.conf`r`nExit 0"
      Test-XosGuest $pm '-Qo /ram/bin/pacman' "/ram/bin/pacman is owned by pacman 3.5.4-1`r`nExit 0"
      $after = @($queries | & pwsh -NoProfile -File $boot -Port $Port -Attach)
      if ($LASTEXITCODE -or $after.Count -ne $lines.Count -or
          ($after[2..($after.Count-1)] -join "`n") -cne ($expected -join "`n")) {
        throw 'Resident queries changed after the transient client'
      }
      Write-Output 'XILIANOS LIVE PACMAN UART CLIENT PASS'
    }
  } finally {
    $commands = if ($start -ceq $view) { @('gui','ui status') } else { 'ui status' }
    if ((Get-XosView $commands) -cne $start) { throw 'Initial view was not restored' }
  }
  Write-Output 'XILIANOS LIVE RESIDENT PACMAN PASS'
  return
}

& pwsh -NoProfile -File "$root/scripts/build_app.ps1" -LinuxAbi -Source "$root/tests/pacman_fixture.c" -Output $fixture
if ($LASTEXITCODE) { throw 'fixture build failed' }
$hashes = @{}
foreach ($file in $pm, $fixture) {
  $bad = & objdump -d -Mintel $file | Select-String '\s(rep(n?z)?|bt|bsf|bsr)\s'
  if ($LASTEXITCODE -or $bad) { throw "Invalid or unsupported code in $file" }
  $hashes[$file] = (Get-FileHash -LiteralPath $file).Hash
  Write-Output "$file SHA256 $($hashes[$file])"
}

$start = Get-XosView @('ui status')
if ($start -cnotin @('UI Shell', $view)) { throw 'Expected idle shell or HD Files home' }
$created = $false
try {
  Test-XosGuest $fixture "init $token" "Fixture ready`r`nExit 0"
  $created = $true
  Test-XosGuest $fixture "init $token" "Fixture refused`r`nExit 1"
  Test-XosGuest $pm "-Q --config $db/c" "alpha 7-1`r`nstar-core 1.2-3`r`nExit 0"
  Test-XosGuest $pm "--query --quiet --config $db/c" "alpha`r`nstar-core`r`nExit 0"
  Test-XosGuest $pm "-Q --config $db/c star-core" "star-core 1.2-3`r`nExit 0"
  Test-XosGuest $pm "-Ql --config $db/c star-core" "star-core /ram/usr/bin/star`r`nstar-core /ram/etc/star.conf`r`nExit 0"
  Test-XosGuest $pm "-Qql --config $db/c alpha" "/ram/usr/bin/alpha`r`nExit 0"
  $missing = "alpha $db/usr/bin/alpha`r`nstar-core $db/usr/bin/star`r`nstar-core $db/etc/star.conf`r`nExit 1"
  Test-XosGuest $pm "-Qqk -r $db --config $db/c" $missing
  Test-XosGuest $pm "-Q --config $db/c ghost" "error: package `"ghost`" not found`r`nExit 1"
  Test-XosGuest $pm "-Q --config $db/c -b $db/b" "star-core 2.0-1`r`nExit 0"
  Test-XosGuest $pm "-Ql --config $db/c -b $db/b" "star-core /ram/usr/bin/star2`r`nExit 0"
} finally {
  try {
    if ($created) { Test-XosGuest $fixture "clean $token" "Fixture removed`r`nExit 0" }
  } finally {
    $commands = if ($start -ceq $view) { @('gui','ui status') } else { 'ui status' }
    if ((Get-XosView $commands) -cne $start) { throw 'Initial view was not restored' }
  }
}
Write-Output 'XILIANOS LIVE PACMAN LOCAL QUERY PASS'
