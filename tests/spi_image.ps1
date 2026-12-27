# Run after scripts/build_spi.ps1.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$root/build/test_spi_image.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror "$root/tests/spi_image.c" -o $exe
if ($LASTEXITCODE) { throw 'SPI test compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'SPI image tests failed' }
