param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$Spi, [switch]$Pair, [switch]$HD)
$ErrorActionPreference = 'Stop'
if ($HD -and ($Pair -or $Spi)) { throw 'Use -HD separately from -Pair or -Spi' }
if ($Pair -and $Spi) { throw 'Choose -Pair or -Spi' }
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/fatfs.ps1" -Stage1 -ShortBootNames:$HD
& "$PSScriptRoot/handoff.ps1"
$name = if ($HD) { 'spi_hd' } elseif ($Pair) { 'spi_pair' } elseif ($Spi) { 'spi_stage' } else { 'stage1' }
$src = @("$root/boot/$name.c","$root/build/fatboot/module.c","$root/build/fatboot/ffunicode.c")
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source $src -SplitSections:$HD
$limit = if ($HD) { 12288 } else { 32768 }
if ($HD) {
  $listing = Join-Path (Split-Path $file) 'guest.lst'
  if (Select-String -LiteralPath $listing -Pattern '\s(rep(n?z)?|bt|bsf|bsr)\s' -Quiet) {
    throw "Unsupported compact instruction in $listing"
  }
}
if ((Get-Item $file).Length -gt $limit) { throw "Stage 1 exceeds $limit byte pROM" }
Copy-Item $file "$root/build/$name.bin"
Write-Output "$root/build/$name.bin"
