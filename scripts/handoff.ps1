$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& nasm -f bin "$root/boot/handoff.asm" -o "$root/build/handoff.bin"
if ($LASTEXITCODE) { throw 'Handoff assembly failed' }
Set-Content "$root/build/handoff.inc" ([IO.File]::ReadAllBytes("$root/build/handoff.bin") -join ',') -Encoding ascii
