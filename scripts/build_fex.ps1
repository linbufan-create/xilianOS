# SPDX-License-Identifier: GPL-3.0-only
# Compile the reviewed fex translation unit for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/fex"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/fex.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'fex.elf') {
      throw 'Native FEX.ELF already exists. Select another path with -Output.'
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

$dir = Join-Path $root ('build/obj_fex_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-fno-ident','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-DXOS_PACMAN=1','-DXLC_LINUX_FS=1',
           '-include',"$pm/include/config.h",'-I',"$pm/include",'-I',"$root/libc/include",
           '-I',"$root/apps",'-I',"$root/libc")
$units = @("$dir/fex.c","$port/compat.c","$pm/strings.c","$pm/posix.c")
foreach ($unit in 'start','string','files','heap','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/fex.c","$dir/fex.elf")
try {
  & python -I -B "$port/prepare.py" $Source "$dir/fex.c"
  if ($LASTEXITCODE) { throw 'fex source verification or preparation failed' }
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    $includes = @()
    if ($unit -eq "$dir/fex.c") {
      $includes = @('-DXOS_FEX_SOURCE=1','-include',"$port/compat.h")
    }
    & clang @target @flags @includes -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  # Retain the Apache-2.0 notice without shipping the symbol table.
  & $linker @ldFlags -m elf_i386 -static --gc-sections --strip-all --undefined=fex_license --fatal-warnings --image-base=0x100000 -e _start -o "$dir/fex.elf" @objects
  if ($LASTEXITCODE) { throw 'fex link failed' }
  $assembly = & objdump -d -Mintel "$dir/fex.elf"
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    $assembly | Select-String '\s(rep(n?z)?|bt|bsf|bsr)\s' -Context 4,1
    throw 'Invalid ELF or unsupported compact instruction in fex'
  }
  Copy-Item -LiteralPath "$dir/fex.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
