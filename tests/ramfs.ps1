# RAMFS capacity, allocation failures and reuse without a connected FPGA.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
$exe = "$root/build/test_ramfs.exe"
. "$PSScriptRoot/video_sources.ps1"
& gcc @videoSources -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/ramfs.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'RAMFS host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'RAMFS checks failed' }
