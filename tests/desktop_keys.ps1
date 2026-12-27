# SPDX-License-Identifier: GPL-3.0-only
# Redirected keyboard input from mirror.ps1, without opening a serial port.
$ErrorActionPreference = 'Stop'
if (![Console]::IsInputRedirected) { throw 'Run tests/mirror.ps1 to supply key events.' }
. "$PSScriptRoot/../scripts/desktop.ps1"

$trace = [Collections.Generic.List[string]]::new()
$raw = "UI GUI Confirm fake [HD]`r`nui launch`r`nUI Shell`r`nExit 2"
function Invoke-XosCommand([string]$Line) {
  $trace.Add($Line)
  switch -CaseSensitive ($Line) {
    'ui apps'   { return 'UI GUI Apps 1/4 [HD]' }
    'ui open'   { return 'UI GUI Confirm test-app [HD]' }
    'ui back'   { return 'UI GUI Home Files [HD]' }
    'ui launch' {
      if ($legacy) { return "$raw`r`nUI Shell" }
      return "$raw`r`nUI GUI Output test-app 1/1 [HD]"
    }
    'ui output' {
      if ($legacy) { return 'Use ui menu|...' }
      return 'UI GUI Output test-app 1/1 [HD]'
    }
    'ui exit'   { return 'UI Shell' }
    'ui gui'    { return 'UI GUI Home Files [HD]' }
    'ui status' { return 'UI GUI Home Files [HD]' }
    default     { throw "Unexpected bridge command $Line" }
  }
}

foreach ($legacy in $false,$true) {
  $trace.Clear()
  $lines = @(Invoke-XosKeys 'gui' $null)
  $expected = if ($legacy) { 'ui gui/ui output/ui status/ui apps/ui open/ui launch' }
              else { 'ui gui/ui apps/ui open/ui launch/ui back/ui output/ui back/ui exit' }
  if (($trace -join '/') -cne $expected) { throw "Unexpected launch sequence $trace" }
  if ($lines[-1] -cne 'UI Shell' -or $lines -cnotcontains $raw) { throw 'Program output lost' }
}
if ($null -ne [Console]::ReadLine()) { throw 'Unconsumed input' }
Write-Output 'XILIANOS DESKTOP KEYS PASS'
