# Host-backed Linux fork snapshot, child exec and parent recovery.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$out = "$root/build/obj_linux_snapshot_$PID"
New-Item -ItemType Directory -Force $out | Out-Null
$exe = "$out/test_linux_snapshot.exe"
& gcc -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/linux_snapshot.c" "$root/kernel/linux_memory.c" -o $exe
if ($LASTEXITCODE -or !(Test-Path -LiteralPath $exe)) { throw 'Linux snapshot host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Linux snapshot host tests failed' }
