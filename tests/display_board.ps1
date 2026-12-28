# Exercise the running kernel through its normal USB terminal. Leaves it running.
param([Parameter(Mandatory)][string]$Port, [switch]$Legacy, [switch]$LegacyDevices)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$commands = @('screen info','ls /dev','clear','color 14 0','cursor 5 12',
              'color 16 0','cursor 80 0','cursor 0 30','color 4 2x',
              'cat /dev/fb0','run /dev/fb0','fb demo','screen info','fb text',
              'run :fb','fb show','screen info','fb text')
if (!$Legacy) {
  $commands += @('screen test','fb test','linux :fb','screen info',
                 'linux :fb','screen test','fb test','screen demo')
}
$commands += @('screen info','info')
$log = ($commands | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach) -join "`n"
$log = $log.Replace("`r","")
Write-Output $log
if ($LASTEXITCODE -or $log -match 'FAIL|Screen only|Unknown command|XL32 FAULT') {
  throw 'Display test failed or screen output leaked to UART'
}
function Assert-ResponseCount([string]$Text, [int]$Count) {
  $n = [regex]::Matches($log,[regex]::Escape($Text)).Count
  if ($n -ne $Count) { throw "Expected $Count occurrence(s) of [$Text], received $n" }
}
$prefix = if ($Legacy) { 'Legacy COM1 mirror' } else { 'C2 direct 80x30 ANSI16' }
$prefix += ' | /dev/fb0 160x120 RGB332 19200 bytes | '
Assert-ResponseCount ($prefix + 'graphics') 2
Assert-ResponseCount 'Access denied' 2
Assert-ResponseCount "run :fb`nlibc fb0 OK - use fb show`nExit 0" 1
Assert-ResponseCount "fb text`nText on" 2
$devices = "ls /dev`n<CHR> fb0"
if (!$Legacy) { $devices += "`n<CHR> console" }
if (!$LegacyDevices) { $devices += "`n<CHR> null`n<CHR> zero`n<CHR> full" }
Assert-ResponseCount "$devices`nclear" 1
if ($Legacy) {
  Assert-ResponseCount ($prefix + 'text') 2
  Assert-ResponseCount 'Direct text requires video C2' 6
} else {
  Assert-ResponseCount ($prefix + 'text') 3
  Assert-ResponseCount 'Usage: cursor 0..79 0..29' 2
  Assert-ResponseCount 'Usage: color 0..15 0..15' 2
  Assert-ResponseCount "linux :fb`ni386 fb0 OK`nExit 0" 2
  Assert-ResponseCount 'TEXT RAM PASS' 2
  Assert-ResponseCount 'FB RAM PASS' 2
}
Write-Output 'XILIANOS DISPLAY BOARD PASS'
