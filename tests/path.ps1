# Mount aliases, path bounds and cwd ownership, no board or SD needed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
$exe = "$root/build/test_path.exe"
. "$PSScriptRoot/video_sources.ps1"
& gcc @videoSources -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/path.c" "$root/kernel/path.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'Working directory host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Working directory host tests failed' }
