param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$image = & "$Hardware/scripts/build_tn20_c.ps1" -Source "$root/kernel/main.c"
if (!$image -or !(Test-Path -LiteralPath $image)) { throw 'No kernel image' }
New-Item -ItemType Directory -Force "$root/build" | Out-Null
Copy-Item -LiteralPath $image -Destination "$root/build/XilianOS.bin"
Write-Output "$root/build/XilianOS.bin"
