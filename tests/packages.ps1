# Run after scripts/packages.ps1 or the regular desktop build.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$root/build/test_packages.exe"
& gcc -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/packages.c" "$root/kernel/pkg.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'Package host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Package host tests failed' }
