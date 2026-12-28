# SPDX-License-Identifier: GPL-3.0-only
# Build an i386 PIE and its only shared dependency without a host CRT or libc.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root ('build/obj_dyn_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$ld = Get-Command ld.lld -ErrorAction SilentlyContinue
$argsLd = @()
if ($ld) {
  $linker = $ld.Source
} else {
  $sysroot = & rustc --print sysroot
  if ($LASTEXITCODE) { throw 'Install ld.lld or Rust for Windows x64' }
  $linker = Join-Path $sysroot 'lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe'
  $argsLd = @('-flavor','gnu')
}
foreach ($unit in 'sum','dyn') {
  & clang --target=i386-linux-gnu -march=i386 -c "$root/tests/dyn/$unit.s" -o "$dir/$unit.o"
  if ($LASTEXITCODE) { throw "i386 assembly failed: $unit" }
}
# A SysV hash table and eager binding keep the dynamic ABI small.
$argsLd += @('-m','elf_i386','--hash-style=sysv','--fatal-warnings','--strip-all','-z','now')
& $linker @argsLd -shared -soname libsum.so -o "$dir/libsum.so" "$dir/sum.o"
if ($LASTEXITCODE) { throw 'libsum.so link failed' }
& $linker @argsLd -pie -e _start --dynamic-linker=/lib/ld-linux.so.2 -o "$dir/dyn" "$dir/dyn.o" "$dir/libsum.so"
if ($LASTEXITCODE) { throw 'dyn link failed' }
foreach ($file in 'libsum.so','dyn') {
  Copy-Item -LiteralPath "$dir/$file" -Destination "$root/build/$file"
  Write-Output (Resolve-Path -LiteralPath "$root/build/$file").Path
}
