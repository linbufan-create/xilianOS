# Preserve the demo as an ELF, including both program headers.
param([switch]$StatusTest, [switch]$SysTest)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($SysTest) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Source "$root/apps/syscheck.c" -Output "$root/build/SYSCHECK.ELF"
  $name = 'syscheck'
} elseif ($StatusTest) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Source "$root/tests/status.c" -Output "$root/build/STATUS.ELF"
  $name = 'status'
} else {
  $elf = & "$PSScriptRoot/build_app.ps1"
  $name = 'demo'
}
$bytes = [IO.File]::ReadAllBytes($elf)
$lines = for ($i = 0; $i -lt $bytes.Length; $i += 32) {
  ($bytes[$i..([Math]::Min($i + 31,$bytes.Length - 1))] -join ',') + ','
}
Set-Content "$root/build/$name.inc" $lines -Encoding ascii
