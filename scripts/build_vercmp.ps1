# SPDX-License-Identifier: GPL-3.0-only
# Compile upstream vercmp and libalpm's comparator for the Linux i386 entry.
param([switch]$Test, [string]$Archive)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$upstream = "$root/build/pacman-3.5.4"
$port = "$root/ports/pacman"
$output = "$root/build/vercmp.elf"
$prepare = @()
if ($Archive) { $prepare = @('--archive', $Archive) }
& python -B "$PSScriptRoot/prepare_pacman.py" @prepare
if ($LASTEXITCODE) { throw 'Failed to verify the pacman source' }

$ld = Get-Command ld.lld -ErrorAction SilentlyContinue
$ldFlags = @()
if ($ld) {
  $linker = $ld.Source
} else {
  $sysroot = & rustc --print sysroot
  if ($LASTEXITCODE) { throw 'Expected ld.lld or Rust for Windows x64' }
  $linker = Join-Path $sysroot 'lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe'
  $ldFlags = @('-flavor','gnu')
}
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-include',"$port/include/config.h",
           '-I',"$port/include",'-I',"$root/libc/include",'-I',"$root/apps",
           '-I',"$upstream/lib/libalpm")
$units = @("$upstream/src/util/vercmp.c", "$upstream/lib/libalpm/version.c", "$port/strings.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$dir = Join-Path $root ('build/obj_vercmp_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$objects = @("$dir/entry.o")
try {
  & clang @target -c "$port/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($source in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($source) + '.o')
    $objects += $obj
    & clang @target @flags -c $source -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $source" }
  }
  & $linker @ldFlags -m elf_i386 -static --gc-sections --fatal-warnings --image-base=0x100000 -e _start -o "$dir/vercmp.elf" @objects
  if ($LASTEXITCODE) { throw 'vercmp link failed' }
  Copy-Item -LiteralPath "$dir/vercmp.elf" -Destination $output
} finally {
  foreach ($file in ($objects + "$dir/vercmp.elf")) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $output).Path

if ($Test) {
  $lines = @(& wsl.exe -d Ubuntu --cd $root --exec bash ./build/pacman-3.5.4/test/util/vercmptest.sh ./build/vercmp.elf)
  Write-Output $lines
  if ($LASTEXITCODE -or $lines -cnotcontains 'All 84 tests successful') {
    throw 'Upstream vercmp suite failed on WSL Ubuntu'
  }
}
