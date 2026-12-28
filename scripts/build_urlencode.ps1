# SPDX-License-Identifier: GPL-3.0-only
# Compile the pinned urlencode translation unit for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/urlencode"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/urlencode.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'urlencode.elf') {
      throw 'Native URLENCODE.ELF already exists. Select another path with -Output.'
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

$dir = Join-Path $root ('build/obj_urlencode_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-DXOS_PACMAN=1','-DXLC_LINUX_FS=1',
           '-include',"$pm/include/config.h",'-I',"$pm/include",'-I',"$root/libc/include",
           '-I',"$root/apps",'-I',"$root/libc")
$units = @("$dir/urlencode.c","$port/compat.c","$pm/posix.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/urlencode.c","$dir/urlencode.elf")
try {
  # Do not resolve quoted includes from a downloaded source directory.
  Copy-Item -LiteralPath $Source -Destination "$dir/urlencode.c"
  $expected = '2ca17298eb60f4970e5f809902cf68a672379ab1c2513f3459d06e96e40ec323'
  if ((Get-FileHash -LiteralPath "$dir/urlencode.c").Hash -ne $expected) {
    throw 'Expected unmodified urlencode 1.6.0 src/main.c'
  }
  # Modify only the private copy. Preserve FF as a byte distinct from EOF,
  # terminate partial escapes, and use the i386 formatter's unsigned hex.
  $code = Get-Content -LiteralPath "$dir/urlencode.c" -Raw -Encoding ascii
  if ([regex]::Matches($code, '    char c;').Count -ne 2 -or
      !$code.Contains('char hex[3];') -or !$code.Contains('"%%%02hhX" : "%%%02hhx"), c);')) {
    throw 'Expected the reviewed urlencode conversion sites'
  }
  $code = $code.Replace('    char c;', '    int c;').Replace('char hex[3];', 'char hex[3] = {0};')
  $code = $code.Replace('"%%%02hhX" : "%%%02hhx"), c);', '"%%%02X" : "%%%02x"), (unsigned)c);')
  $code = $code.Replace('Usage: urlencode [OPTION]', 'Usage: urlencode [-f FILE] [OPTION]')
  Set-Content -LiteralPath "$dir/urlencode.c" -Value $code -NoNewline -Encoding ascii
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    $includes = @()
    if ($unit -eq "$dir/urlencode.c") {
      $includes = @('-DXOS_URLENCODE_SOURCE=1','-include',"$port/compat.h")
    }
    & clang @target @flags @includes -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  & $linker @ldFlags -m elf_i386 -static --gc-sections --fatal-warnings --image-base=0x100000 -e _start -o "$dir/urlencode.elf" @objects
  if ($LASTEXITCODE) { throw 'urlencode link failed' }
  $assembly = & objdump -d -Mintel "$dir/urlencode.elf"
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    throw 'Invalid ELF or unsupported compact instruction in urlencode'
  }
  Copy-Item -LiteralPath "$dir/urlencode.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
