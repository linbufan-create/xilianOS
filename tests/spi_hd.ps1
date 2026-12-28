# Local selector tests with read-only simulated NOR and UART ports.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
$exe = "$root/build/test_spi_hd.exe"
& gcc -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror -I "$root/tests/ports" "$root/tests/spi_hd.c" -o $exe
if ($LASTEXITCODE) { throw 'HD selector test compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'HD selector tests failed' }
