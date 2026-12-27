# Offline checks. No serial port, FPGA or mounted SD card needed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
. "$PSScriptRoot/video_sources.ps1"
$exe = "$root/build/test_display.exe"
& gcc @videoSources -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/display.c" "$root/kernel/linux_fs.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'Display host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Display host tests failed' }
