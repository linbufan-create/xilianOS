# SPDX-License-Identifier: GPL-3.0-only
# Compile the original GNU Hello translation unit for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/hello"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/hello.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'hello.elf') {
      throw 'Native HELLO.ELF already exists. Select another path with -Output.'
    }
  }
}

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

$dir = Join-Path $root ('build/obj_hello_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-I',$dir,'-I',$port,
           '-I',"$root/libc/include",'-I',"$root/apps",'-I',"$pm/include")
$units = @("$dir/hello.c","$port/compat.c","$pm/getopt.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/hello.c","$dir/hello.elf")
try {
  # Do not resolve quoted includes from a downloaded source directory.
  Copy-Item -LiteralPath $Source -Destination "$dir/hello.c"
  $expected = 'c1cc8989d3fc7b3cc97fca71278b1097b035b755607ea7629753d7a57f107252'
  if ((Get-FileHash -LiteralPath "$dir/hello.c").Hash -ne $expected) {
    throw 'Expected unmodified GNU Hello 2.12.3 src/hello.c'
  }
  foreach ($name in 'config','error','wchar','system','closeout','configmake','dirname',
                    'gettext','progname','propername','version-etc','xalloc') {
    $generated += "$dir/$name.h"
    Set-Content -LiteralPath "$dir/$name.h" -Encoding ascii -Value '#include "compat.h"'
  }
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    & clang @target @flags -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  & $linker @ldFlags -m elf_i386 -static --gc-sections --fatal-warnings --image-base=0x100000 -e _start -o "$dir/hello.elf" @objects
  if ($LASTEXITCODE) { throw 'hello link failed' }
  Copy-Item -LiteralPath "$dir/hello.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
