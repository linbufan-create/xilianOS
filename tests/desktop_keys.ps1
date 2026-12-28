# SPDX-License-Identifier: GPL-3.0-only
# Redirected keyboard input from mirror.ps1, without opening a serial port.
$ErrorActionPreference = 'Stop'
if (![Console]::IsInputRedirected) { throw 'Run tests/mirror.ps1 to supply key events.' }
. "$PSScriptRoot/../scripts/desktop.ps1"

$trace = [Collections.Generic.List[string]]::new()
$badList = $false
$raw = "UI GUI Confirm fake [HD]`r`nui launch`r`nUI Shell`r`nExit 2"
function Invoke-XosCommand([string]$Line) {
  $trace.Add($Line)
  switch -CaseSensitive ($Line) {
    'ui apps'   {
      if ($badList) { return 'UI GUI Apps 1/9 Pinned [HD]' }
      return 'UI GUI Apps 1/6 [HD]'
    }
    'ui first' {
      if ($legacy) { return 'Use ui menu|...' }
      return 'UI GUI Apps 1/6 [HD]'
    }
    'ui last' {
      if ($legacy) { return 'Unknown command' }
      return 'UI GUI Apps 6/6 [HD]'
    }
    'ui pageup' {
      if ($legacy) { return 'UI GUI Apps 1/6 [HD]' }
      return 'UI GUI Apps 2/6 [HD]'
    }
    'ui pagedown' { return 'UI GUI Apps 5/6 [HD]' }
    'ui pin' {
      if ($legacy) { return 'Use ui menu|...' }
      return 'UI GUI Apps 1/6 [HD]'
    }
    'ui pinup' { return 'UI GUI Apps 1/2 Pinned [HD]' }
    'ui pindown' {
      if ($legacy) { return 'Unknown command' }
      return 'UI GUI Apps 2/2 Pinned [HD]'
    }
    'ui favorites' {
      if ($orderList) { return 'UI GUI Apps 1/2 Pinned [HD]' }
      if ($legacy) { return 'Unknown command' }
      if ($trace.IndexOf($Line) -ne $trace.LastIndexOf($Line)) { return 'UI GUI Apps 1/6 [HD]' }
      if ($trace.Contains('ui pin')) { return 'UI GUI Apps 1/1 Pinned [HD]' }
      return 'UI GUI Apps 0/0 Pinned [HD]'
    }
    'ui recent' {
      if ($legacy) { return 'Unknown command' }
      if ($trace.IndexOf($Line) -ne $trace.LastIndexOf($Line)) { return 'UI GUI Apps 1/6 [HD]' }
      if ($trace.Contains('ui pin')) { return 'UI GUI Apps 1/2 Recent [HD]' }
      return 'UI GUI Apps 0/0 Recent [HD]'
    }
    'ui forget' {
      if ($legacy) { return 'Unknown command' }
      return 'UI GUI Clear Recent [HD]'
    }
    'ui forget all' { return 'UI GUI Apps 0/0 Recent [HD]' }
    'ui toggle' { return 'UI TUI Home Files' }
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
    'ui home'   { return 'UI GUI Home Files [HD]' }
    'ui status' {
      if ($trace.Contains('ui apps')) { return 'UI GUI Apps 1/6 [HD]' }
      return 'UI GUI Home Files [HD]'
    }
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
# The console uses ConsoleKey names. Viewer tokens are valid only in a
# current list, never on Home, review, output or a known W0 panel.
function Assert-AppKeys([string]$Viewer, [bool]$Legacy, [string]$Expected) {
  $trace.Clear()
  $lines = @(Invoke-XosKeys 'gui' $Viewer)
  if (($trace -join '/') -cne $Expected -or $lines[-1] -cne 'UI Shell') {
    throw "Unexpected launcher navigation: $trace"
  }
}
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui pagedown/ui first/ui last/ui pageup/ui open/ui launch/ui back/ui home/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui first/ui last/ui pageup/ui pagedown/ui open/ui back/ui home/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui apps/ui first/ui status/ui last/ui status/ui pageup/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui switch/ui status/ui apps/ui exit'
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui pin/ui open/ui launch/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui pin/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui apps/ui pin/ui status/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui switch/ui status/ui apps/ui exit'
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui pin/ui favorites/ui open/ui launch/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui favorites/ui favorites/ui back/ui toggle/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui apps/ui favorites/ui status/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui switch/ui status/ui apps/ui exit'
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui pin/ui recent/ui open/ui launch/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui recent/ui recent/ui back/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui apps/ui recent/ui status/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui switch/ui status/ui apps/ui exit'
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui pin/ui recent/ui forget/ui forget all/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui pin/ui recent/ui forget/ui back/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui pin/ui recent/ui forget/ui forget all/ui exit'
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui recent/ui exit'
$orderList = $true
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui favorites/ui pindown/ui pinup/ui open/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui favorites/ui pindown/ui pinup/ui exit'
Assert-AppKeys 'viewer' $true 'ui gui/ui apps/ui favorites/ui pindown/ui status/ui exit'
Write-Output 'XILIANOS FAVORITES ORDER BRIDGE PASS'
$badList = $true
Assert-AppKeys 'viewer' $false 'ui gui/ui apps/ui exit'
Assert-AppKeys '' $false 'ui gui/ui apps/ui exit'
if ($null -ne [Console]::ReadLine()) { throw 'Unconsumed input' }
Write-Output 'XILIANOS CLEAR RECENT BRIDGE PASS'
Write-Output 'XILIANOS RECENT APPS BRIDGE PASS'
Write-Output 'XILIANOS FAVORITES VIEW BRIDGE PASS'
Write-Output 'XILIANOS LAUNCHER BRIDGE PASS'
Write-Output 'XILIANOS DESKTOP KEYS PASS'
