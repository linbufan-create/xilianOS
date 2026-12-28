# SPDX-License-Identifier: GPL-3.0-only
# Compile the reviewed grepcidr translation unit for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/grepcidr"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/grepcidr.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'grepcidr.elf') {
      throw 'Native GREPCIDR.ELF already exists. Select another path with -Output.'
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

$dir = Join-Path $root ('build/obj_grepcidr_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-DXOS_PACMAN=1','-DXLC_LINUX_FS=1',
           '-include',"$pm/include/config.h",'-I',"$pm/include",'-I',"$root/libc/include",
           '-I',"$root/apps",'-I',"$root/libc")
$units = @("$dir/grepcidr.c","$port/compat.c","$pm/getopt.c","$pm/posix.c","$pm/strings.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/grepcidr.c","$dir/grepcidr.elf")
try {
  # Do not resolve quoted includes from a downloaded source directory.
  Copy-Item -LiteralPath $Source -Destination "$dir/grepcidr.c"
  $expected = '437b694ac7048fd5f340aa06ea8b52b18533be5f703aca9122dd59ad7767ad30'
  if ((Get-FileHash -LiteralPath "$dir/grepcidr.c").Hash -ne $expected) {
    throw 'Expected unmodified grepcidr 2.0 grepcidr.c'
  }
  # Adapt the private copy only. There is no socket API on the target.
  $code = Get-Content -LiteralPath "$dir/grepcidr.c" -Raw -Encoding ascii
  foreach ($header in 'sys/socket.h','netinet/in.h','arpa/inet.h','memory.h') {
    $code = $code.Replace("#include <$header>", '')
  }
  # Limit initial heap usage, avoid signed overflow in IPv4 masks and
  # keep the last unterminated line at an exact buffer-size boundary.
  $code = $code.Replace('INIT_NETWORKS'+"`t8192", 'INIT_NETWORKS 64')
  $code = $code.Replace('(1 << (32-maskbits))', '(1u << (32-maskbits))')
  $code = $code.Replace('(IP[0]<<24)', '((unsigned)IP[0]<<24)')
  $code = $code.Replace("bufcur = len;`n`t}`n`treturn 0;", "bufcur = len;`n`t}`n`treturn bufcur != 0;")
  if (!$code.Contains('return bufcur != 0;') -or !$code.Contains('INIT_NETWORKS 64')) {
    throw 'Unexpected grepcidr conversion sites'
  }
  # Explicit library calls avoid compiler-generated REP MOVS and BT.
  $code = $code.Replace('array6[patterns6++] = *newspec;', 'memcpy(&array6[patterns6++], newspec, sizeof *newspec);')
  $code = $code.Replace('array6[item] = array6[item-1];', 'memcpy(&array6[item], &array6[item-1], sizeof *array6);')
  $code = $code.Replace("((*line=='#')||(*line=='\n')||(*line=='\r'))", '(*line && strchr("#\n\r", *line))')
  Set-Content -LiteralPath "$dir/grepcidr.c" -Value $code -NoNewline -Encoding ascii
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    $includes = @()
    if ($unit -eq "$dir/grepcidr.c") { $includes = @('-DXOS_GREPCIDR_SOURCE=1','-include',"$port/compat.h") }
    & clang @target @flags @includes -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  & $linker @ldFlags -m elf_i386 -static --gc-sections --fatal-warnings --image-base=0x100000 -e _start -o "$dir/grepcidr.elf" @objects
  if ($LASTEXITCODE) { throw 'grepcidr link failed' }
  $assembly = & objdump -d -Mintel "$dir/grepcidr.elf"
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    $assembly | Select-String '\s(rep(n?z)?|bt|bsf|bsr)\s' -Context 3,1
    throw 'Invalid ELF or unsupported compact instruction in grepcidr'
  }
  Copy-Item -LiteralPath "$dir/grepcidr.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
