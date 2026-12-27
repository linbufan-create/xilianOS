# Run after scripts/build_flash.ps1.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$root/build/test_embedded.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror "$root/tests/embedded.c" -o $exe
if ($LASTEXITCODE) { throw 'Embedded test compile failed' }
& $exe "$root/build/XOSBOOT.BIN"
if ($LASTEXITCODE) { throw 'Embedded image test failed' }
