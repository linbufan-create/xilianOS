# Linux descriptor, directory cookie and RAM file lifetime regression.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
$exe = "$root/build/test_linux_fs.exe"
. "$PSScriptRoot/video_sources.ps1"
& gcc @videoSources -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/linux_fs.c" "$root/kernel/linux_fs.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'Linux file ABI host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Linux file ABI host tests failed' }
