# Build the desktop, boot stage, two create-only installers and a read-only probe.
# This script does not open the serial or JTAG port.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch',
      [ValidatePattern('\A[0-9]{4}\z')][string]$RestoreEnv)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envOptions = @{}
if ($PSBoundParameters.ContainsKey('RestoreEnv')) { $envOptions.RestoreEnv = $RestoreEnv }
& "$PSScriptRoot/provision_sd.ps1" -HD -Hardware $Hardware @envOptions
if ((Get-Item -LiteralPath "$root/build/XOSBOOT.BIN").Length -gt 131072) {
  throw 'XOS1 image exceeds slot C'
}
Copy-Item -LiteralPath "$root/build/XOSBOOT.BIN" -Destination "$root/build/XOSHD.BIN"
& "$PSScriptRoot/build_stage1.ps1" -HD -Hardware $Hardware
if ((Get-Item -LiteralPath "$root/build/spi_hd.bin").Length -gt 12288) {
  throw 'HD boot stage exceeds the 12 KiB wide desktop budget'
}
foreach ($src in 'tests/spi_hd_slot','boot/install_hd') {
  $file = & "$Hardware/scripts/build_tn20_c.ps1" -Source "$root/$src.c"
  $name = Split-Path -Leaf $src
  $listing = Join-Path (Split-Path $file) 'guest.lst'
  if (Select-String -LiteralPath $listing -Pattern '\s(rep(n?z)?|bt|bsf|bsr)\s' -Quiet) {
    throw "Unsupported compact instruction in $listing"
  }
  Copy-Item -LiteralPath $file -Destination "$root/build/$name.bin"
}
$files = 'XOSHD.BIN','spi_hd.bin','spi_hd_slot.bin','install_hd.bin','provision_hd.bin'
Get-FileHash -LiteralPath $files.ForEach({ Join-Path "$root/build" $_ }) | Format-List Hash,Path
