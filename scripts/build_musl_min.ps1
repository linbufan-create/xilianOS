# SPDX-License-Identifier: GPL-3.0-only
# Use Zig's stock i386 musl including its own _start and TLS setup.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root ('build/obj_musl_min_' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $dir
& zig cc -target x86-linux-musl -mcpu=i386 -static -fno-pie -no-pie -Os -s -Wall -Werror `
    '-Wl,--image-base=0x100000' "$root/tests/linux_musl_min.c" -o "$dir/MUSLMIN.ELF"
if ($LASTEXITCODE) { throw 'Minimal musl cross-build failed' }
Copy-Item -LiteralPath "$dir/MUSLMIN.ELF" -Destination "$root/build/MUSLMIN.ELF"
Write-Output (Resolve-Path -LiteralPath "$root/build/MUSLMIN.ELF").Path
