# Exercise page accounting with a host-side SDRAM buffer.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
$exe = "$root/build/test_maps.exe"
& gcc -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/maps.c" "$root/kernel/linux_memory.c" -o $exe
if ($LASTEXITCODE) { throw 'Memory ABI host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Memory ABI host tests failed' }
