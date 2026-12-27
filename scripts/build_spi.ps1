# Build only. No access to a board, Flash or SD card.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/build.ps1" -Hardware $Hardware -Pack
& "$PSScriptRoot/build_stage1.ps1" -Hardware $Hardware -Spi
foreach ($src in 'tests/spi_slot', 'boot/install_spi') {
  $file = & "$Hardware/scripts/build_tn20_c.ps1" -Source "$root/$src.c"
  $name = Split-Path -Leaf $src
  Copy-Item -LiteralPath $file -Destination "$root/build/$name.bin"
}
Get-FileHash -LiteralPath @('XOSBOOT.BIN','spi_stage.bin','spi_slot.bin','install_spi.bin').ForEach({
  Join-Path "$root/build" $_
}) | Format-List Hash,Path
