#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Run each upstream vector through the actual UART guest, including its mirror.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$homeView = 'UI GUI Home Files [HD]'
$file = "$root/build/vercmp.elf"

function Get-XosView([string[]]$Commands) {
  $lines = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -ne (2 + 2 * $Commands.Count) -or
      $lines[-2] -cne 'ui status') {
    throw "Unexpected XilianOS session on $Port"
  }
  return $lines[-1]
}

function Test-XosVersion([string]$A, [string]$B, [int]$Expected) {
  if ((Get-FileHash -LiteralPath $file).Hash -cne $hash) { throw 'ELF changed during test' }
  $output = & "$root/scripts/run_elf.ps1" -Port $Port -File $file -Arguments "$A $B"
  if ($output -cne "$Expected`r`nExit 0") {
    throw "vercmp $A $B expected $Expected and exit 0, got [$output]"
  }
  Write-Output "ok $A $B -> $Expected"
}

& pwsh -NoProfile -File "$root/scripts/build_vercmp.ps1"
if ($LASTEXITCODE) { throw 'vercmp build failed' }
$hash = (Get-FileHash -LiteralPath $file).Hash
Write-Output "vercmp.elf SHA256 $hash"
$vectors = foreach ($line in Get-Content -LiteralPath "$root/build/pacman-3.5.4/test/util/vercmptest.sh") {
  if ($line -cmatch '^runtest\s') {
    if ($line -cnotmatch '^runtest\s+([0-9a-z.:-]+)\s+([0-9a-z.:-]+)\s+(-1|0|1)\s*$') {
      throw "Unexpected upstream test [$line]"
    }
    [pscustomobject]@{ A = $Matches[1]; B = $Matches[2]; Expected = [int]$Matches[3] }
  }
}
if ($vectors.Count -ne 42) { throw "Expected 42 upstream pairs, got $($vectors.Count)" }
$start = Get-XosView @('ui status')
if ($start -cnotin @('UI Shell', $homeView)) { throw 'Expected idle shell or HD Files home' }
try {
  foreach ($v in $vectors) {
    Test-XosVersion $v.A $v.B $v.Expected
    Test-XosVersion $v.B $v.A (-$v.Expected)
  }
} finally {
  $commands = if ($start -ceq $homeView) { @('gui', 'ui status') } else { 'ui status' }
  if ((Get-XosView $commands) -cne $start) { throw 'Initial view was not restored' }
}
Write-Output 'XILIANOS LIVE LIBALPM VERCMP PASS (84 comparisons)'
