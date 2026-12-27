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
    'ui switch' {
      if ($legacy) { return 'Use ui menu|...' }
      return 'UI GUI Switcher Notes [HD]'
    }
    'ui prev'   { return 'UI GUI Switcher Files [HD]' }
    'ui next'   { return 'UI GUI Switcher System [HD]' }
    'ui files'  { return 'UI GUI Folder 2/8 [HD]' }
    'ui system' { return 'UI GUI System [HD]' }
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
# Match the real viewer's redirected-stdin path, without a serial device.
function Read-XosMirror($Viewer, [string]$Status, [switch]$LocalTasks) {
  $oldPanel = $legacy -and $trace.Contains('ui switch')
  if ([bool]$LocalTasks -ne $oldPanel) { throw 'Wrong task switch capability' }
}
foreach ($legacy in $false,$true) {
  $trace.Clear()
  $lines = @(Invoke-XosKeys 'gui' 'viewer')
  $expected = if ($legacy) { 'ui gui/ui switch/ui status/ui exit' }
              else { 'ui gui/ui switch/ui back/ui switch/ui prev/ui files/ui switch/ui next/ui system/ui apps/ui open/ui exit' }
  if (($trace -join '/') -cne $expected -or $lines[-1] -cne 'UI Shell') {
    throw "Unexpected task switch sequence $trace"
  }
}
if ($null -ne [Console]::ReadLine()) { throw 'Unconsumed input' }
Write-Output 'XILIANOS DESKTOP KEYS PASS'
