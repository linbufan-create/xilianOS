# SPDX-License-Identifier: GPL-3.0-only
# Optional PC smoke test using Zig's stock musl, including its own _start.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root ('build/obj_musl_' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $dir
$null = New-Item -ItemType Directory -Path "$root/build/pc" -Force
& zig cc -target x86-linux-musl -mcpu=i386 -static -fno-pie -no-pie -Os -s -Wall -Werror `
    '-Wl,--image-base=0x100000' "$root/tests/linux_musl.c" -o "$dir/MUSL.ELF"
if ($LASTEXITCODE) { throw 'musl cross-build failed' }
Copy-Item -LiteralPath "$dir/MUSL.ELF" -Destination "$root/build/pc/MUSL.ELF"
Write-Output (Resolve-Path -LiteralPath "$root/build/pc/MUSL.ELF").Path
