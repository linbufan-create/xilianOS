#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Check the USB task picker on a running HD kernel that predates F5.
# No ELF upload, boot, storage writes or note editing. Restore Files home.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port,
      [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
. "$root/scripts/mirror.ps1"
$start = 'UI GUI Home Files [HD]'
$system = 'UI GUI System [HD]'
$storage = 'UI GUI Volumes /ram [HD]'

function Read-XosStatus {
  $reply = @('ui status' | & pwsh -NoProfile -File $boot -Attach -Port $Port)
  if ($LASTEXITCODE -or $reply.Count -ne 4 -or $reply[2] -cne 'ui status') {
    throw 'Expected idle desktop'
  }
  return $reply[-1]
}

function Invoke-XosCommand([string]$Line) {
  if ($Line -cne 'ui dump') { throw "Unexpected frame request $Line" }
  $reply = @($Line | & pwsh -NoProfile -File $boot -Attach -Port $Port)
  if ($LASTEXITCODE -or $reply.Count -ne 185 -or $reply[2] -cne $Line) {
    throw 'Unexpected frame reply'
  }
  Write-Host $reply[-1]
  return $reply[3..184] -join "`r`n"
}

function Test-DockSelection([string]$Before, [string]$Key, [string]$After) {
  if ((Read-XosStatus) -cne $Before) { throw "Expected $Before" }
  $frame = Get-XosMirrorFrame $Before -LocalTasks
  if ((Read-XosStatus) -cne $Before) { throw 'View changed during frame readback' }
  $event = @($frame | & python -B "$PSScriptRoot/mirror_host.py" $Hardware --dock-key)
  if ($LASTEXITCODE -or $event.Count -ne 1 -or $event[0] -cne $Key) { throw 'Unexpected viewer key' }
  Write-Output "$Before -> $Key"
  $states = @($event[0] | & pwsh -NoProfile -File $boot -Attach -Port $Port -Desktop GUI)
  if ($LASTEXITCODE -or (($states -cmatch '^UI ') -join '|') -cne "$Before|$After") {
    throw "Expected $After"
  }
  if ((Read-XosStatus) -cne $After) { throw 'View did not change on the board' }
  Write-Output $After
}

if ((Read-XosStatus) -cne $start) { throw "Expected $start" }
$probe = @('ui switch' | & pwsh -NoProfile -File $boot -Attach -Port $Port)
if ($LASTEXITCODE -or $probe[2] -cne 'ui switch') { throw 'Cannot check switcher support' }
if ($probe[-1] -cmatch '^UI GUI Switcher (Files|Notes|System) \[HD\]$') {
  $null = 'ui back' | & pwsh -NoProfile -File $boot -Attach -Port $Port
  if ($LASTEXITCODE -or (Read-XosStatus) -cne $start) { throw 'Cannot cancel switcher' }
  throw 'This kernel has a native switcher. The legacy test does not apply.'
}
if (!$probe[-1].StartsWith('Use ui menu|')) { throw 'Unknown switcher response' }
Write-Output $probe[-1]
try {
  Test-DockSelection $start 'F3' $system
  Test-DockSelection $system 'F1' $storage
} finally {
  $view = Read-XosStatus
  if ($view -ceq $system -or $view -ceq $storage) {
    $commands = if ($view -ceq $system) { @('ui files','ui home') } else { 'ui home' }
    $null = $commands | & pwsh -NoProfile -File $boot -Attach -Port $Port
    if ($LASTEXITCODE) { throw 'Failed to return home' }
  }
  if ((Read-XosStatus) -cne $start) { throw "Expected $start after test" }
  Write-Output $start
}
Write-Output 'XILIANOS LIVE DOCK TASKS PASS'
