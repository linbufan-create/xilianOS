# SPDX-License-Identifier: GPL-3.0-only
# Boot the built kernel with an RTL compact core and real COM2 serializer.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. "$Hardware/scripts/prepare_tn20.ps1"
$work = "$root/build/obj_wifi_" + [guid]::NewGuid().ToString('N')
New-Item -ItemType Directory -Path $work | Out-Null
& objcopy -I binary -O verilog --change-addresses 0x2000 "$root/build/XilianOS.bin" "$work/image.hex"
if ($LASTEXITCODE) { throw 'Kernel hex conversion failed' }
$files = foreach ($name in 'pkg','dec_pkg','decoder','regfile','alu','uart16550') {
  "$Hardware/rtl/xilian32_$name.sv"
}
$files += "$Hardware/fpga/rtl/xilian32_muldiv_iter.sv","$Hardware/fpga/rtl/xilian32_compact.sv"
$sources = foreach ($file in $files) {
  Copy-Item -LiteralPath $file -Destination $work
  Split-Path -Leaf $file
}
Invoke-Tn20Simulation -Root $PSScriptRoot -OutputDir $work -Top tb_xos_wifi -Sources $sources
if (!(Select-String -LiteralPath "$work/sim.log" -Pattern '^XILIANOS COM2 RTL PASS$' -Quiet)) {
  throw 'Missing COM2 pass marker'
}
