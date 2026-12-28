# SPDX-License-Identifier: GPL-3.0-only
# Compile the reviewed csvquote translation unit for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/csvquote"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/csvquote.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'csvquote.elf') {
      throw 'Native CSVQUOTE.ELF already exists. Select another path with -Output.'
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

$dir = Join-Path $root ('build/obj_csvquote_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-DXOS_PACMAN=1','-DXLC_LINUX_FS=1',
           '-include',"$pm/include/config.h",'-I',"$pm/include",'-I',"$root/libc/include",
           '-I',"$root/apps",'-I',"$root/libc")
$units = @("$dir/csvquote.c","$port/compat.c","$pm/getopt.c","$pm/posix.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/csvquote.c","$dir/csvquote.elf")
try {
  & python -I -B "$port/prepare.py" $Source "$dir/csvquote.c"
  if ($LASTEXITCODE) { throw 'csvquote source verification or preparation failed' }
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    $includes = @()
    if ($unit -eq "$dir/csvquote.c") {
      $includes = @('-DXOS_CSVQUOTE_SOURCE=1','-include',"$port/compat.h")
    }
    & clang @target @flags @includes -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  # Retain the MIT notice. Omitting symbol tables saves one 10 KiB tar record.
  & $linker @ldFlags -m elf_i386 -static --gc-sections --strip-all --undefined=csvquote_license --fatal-warnings --image-base=0x100000 -e _start -o "$dir/csvquote.elf" @objects
  if ($LASTEXITCODE) { throw 'csvquote link failed' }
  $assembly = & objdump -d -Mintel "$dir/csvquote.elf"
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    $assembly | Select-String '\s(rep(n?z)?|bt|bsf|bsr)\s' -Context 4,1
    throw 'Invalid ELF or unsupported compact instruction in csvquote'
  }
  Copy-Item -LiteralPath "$dir/csvquote.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
