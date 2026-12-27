param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$Spi)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/fatfs.ps1" -Stage1
& "$PSScriptRoot/handoff.ps1"
$name = if ($Spi) { 'spi_stage' } else { 'stage1' }
$src = @("$root/boot/$name.c","$root/build/fatboot/module.c","$root/build/fatboot/ffunicode.c")
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source $src
if ((Get-Item $file).Length -gt 32768) { throw 'Stage 1 exceeds pROM' }
Copy-Item $file "$root/build/$name.bin"
Write-Output "$root/build/$name.bin"
