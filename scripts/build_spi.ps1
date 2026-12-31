# Build only. No access to a board, Flash or SD card.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [string]$RecoveryImage,
      [ValidatePattern('\A[0-9]{4}\z')][string]$RestoreEnv)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envOptions = @{}
if ($PSBoundParameters.ContainsKey('RestoreEnv')) { $envOptions.RestoreEnv = $RestoreEnv }
if ($RecoveryImage) {
  $RecoveryImage = (Resolve-Path -LiteralPath $RecoveryImage).Path
  if ((Split-Path -Parent $RecoveryImage) -eq (Join-Path $root 'build')) {
    throw 'Keep the recovery copy outside the build output path'
  }
}
& "$PSScriptRoot/build.ps1" -Hardware $Hardware -Pack @envOptions
if ($RecoveryImage) {
  & python "$PSScriptRoot/pack_pair.py" $RecoveryImage
  if ($LASTEXITCODE) { throw 'Pair validation failed' }
  & "$PSScriptRoot/build_stage1.ps1" -Hardware $Hardware -Pair
  $sources = 'tests/spi_pair_slot', 'boot/install_pair'
  $products = 'XOSBOOT.BIN','spi_pair.bin','spi_pair_slot.bin','install_pair.bin'
} else {
  & "$PSScriptRoot/build_stage1.ps1" -Hardware $Hardware -Spi
  $sources = 'tests/spi_slot', 'boot/install_spi'
  $products = 'XOSBOOT.BIN','spi_stage.bin','spi_slot.bin','install_spi.bin'
}
foreach ($src in $sources) {
  $file = & "$Hardware/scripts/build_tn20_c.ps1" -Source "$root/$src.c"
  $name = Split-Path -Leaf $src
  Copy-Item -LiteralPath $file -Destination "$root/build/$name.bin"
}
Get-FileHash -LiteralPath $products.ForEach({
  Join-Path "$root/build" $_
}) | Format-List Hash,Path
