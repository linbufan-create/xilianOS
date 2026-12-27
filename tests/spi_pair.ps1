# Requires scripts/build_spi.ps1 -RecoveryImage. No board access.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$root/build/test_spi_pair.exe"
& gcc -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror -I "$root/tests/ports" "$root/tests/spi_pair.c" -o $exe
if ($LASTEXITCODE) { throw 'Pair test compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Pair boot or installer checks failed' }
