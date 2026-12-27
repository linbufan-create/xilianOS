param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/fatfs.ps1" -Stage1
& "$PSScriptRoot/handoff.ps1"
$src = @("$root/boot/stage1.c","$root/build/fatboot/module.c","$root/build/fatboot/ffunicode.c")
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source $src
if ((Get-Item $file).Length -gt 32768) { throw 'Stage 1 exceeds pROM' }
Copy-Item $file "$root/build/stage1.bin"
Write-Output "$root/build/stage1.bin"
