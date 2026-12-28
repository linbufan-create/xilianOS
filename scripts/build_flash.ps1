# Build only. Requires WSL Ubuntu, Python 3 and liblz4.so.1 for compression.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/build.ps1" -Hardware $Hardware -Pack -ShellOnly -FitProm
Push-Location $root
try {
  & wsl -d Ubuntu --exec python3 scripts/flash_pack.py
  if ($LASTEXITCODE) { throw 'Compression failed' }
} finally {
  Pop-Location
}
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source "$root/boot/embedded.c"
if ((Get-Item $file).Length -gt 51200) { throw 'Embedded kernel exceeds C2 pROM capacity' }
Copy-Item -LiteralPath $file -Destination "$root/build/embedded.bin"
Write-Output "$root/build/embedded.bin"
