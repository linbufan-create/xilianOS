$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
# A running kernel must leave RAMFS intact until the new image is verified.
foreach ($name in 'handoff','handoff_warm') {
  $stage = if ($name -eq 'handoff') { '0x40000' } else { '0x100000' }
  & nasm -f bin "-DXOS_STAGE=$stage" "$root/boot/handoff.asm" -o "$root/build/$name.bin"
  if ($LASTEXITCODE) { throw 'Handoff assembly failed' }
  Set-Content "$root/build/$name.inc" ([IO.File]::ReadAllBytes("$root/build/$name.bin") -join ',') -Encoding ascii
}
