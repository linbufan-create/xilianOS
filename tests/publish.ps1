# Requires scripts/build.ps1 -Pack and host GCC.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = "$root/build/test_publish.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror -fno-builtin "$root/tests/publish.c" "$root/build/fatfs/module.c" "$root/build/fatfs/ffunicode.c" -o $exe
if ($LASTEXITCODE) { throw 'SD host compile failed' }
& $exe "$root/build/XOSBOOT.BIN"
if ($LASTEXITCODE) { throw 'SD host checks failed' }
