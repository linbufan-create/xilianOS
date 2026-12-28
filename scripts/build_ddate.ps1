# SPDX-License-Identifier: GPL-3.0-only
# Compile the reviewed ddate conversion routines for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/ddate"
$pm = "$root/ports/pacman"
if (!$Output) {
  $Output = "$root/build/ddate.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'ddate.elf') {
      throw 'Native DDATE.ELF already exists. Select another path with -Output.'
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

$dir = Join-Path $root ('build/obj_ddate_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$target = @('--target=i386-linux-gnu','-march=i386')
$flags = @('-std=c11','-Oz','-ffreestanding','-nostdlibinc','-msoft-float','-mno-sse',
           '-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector','-fno-unwind-tables',
           '-fno-asynchronous-unwind-tables','-ffunction-sections','-fdata-sections',
           '-Wall','-Wextra','-Werror','-DXOS_INT80=1','-I',$dir,'-I',$port,
           '-I',"$root/libc/include",'-I',"$root/apps",'-I',"$pm/include")
$units = @("$port/main.c")
foreach ($unit in 'start','string','heap','files','stdio','format') {
  $units += "$root/libc/$unit.c"
}

$objects = @("$dir/entry.o")
$generated = @("$dir/ddate.c","$dir/ddate.elf")
try {
  # Do not resolve quoted includes from a downloaded source directory.
  Copy-Item -LiteralPath $Source -Destination "$dir/ddate.c"
  $expected = '62bbbc20376043f03b6ef67cc4d80f944c53ebd5e47bd9e929aea7fcbd7d23bd'
  if ((Get-FileHash -LiteralPath "$dir/ddate.c").Hash -ne $expected) {
    throw 'Expected unmodified ddate 0.2.2 ddate.c'
  }
  # Keep upstream makeday, format and calendar data. The board has no
  # wall clock or entropy source. The adapter accepts explicit dates only.
  $code = Get-Content -LiteralPath "$dir/ddate.c" -Raw -Encoding ascii
  $first = $code.IndexOf('/* select a random string */')
  $last = $code.IndexOf("void format(char *buf, const char* fmt, struct disc_time dt)`n{")
  if ($first -lt 0 -or $last -le $first) { throw 'Unexpected ddate entry layout' }
  $code = $code.Remove($first,$last-$first)
  $code = $code.Replace("case '.': wibble=sel(excl, ARRAY_SIZE(excl));", "case '.':")
  $code = $code.Replace('sprintf(snarf,', 'snprintf(snarf, sizeof snarf,')
  $code = $code.Replace("case 'H': if(dt.day==4||dt.day==49)", "case 'H': if(dt.day==4||dt.day==49) {")
  $code = $code.Replace('wibble=holyday[dt.season][dt.day==49]; break;', 'wibble=holyday[dt.season][dt.day==49]; } break;')
  # An implicit St. Tib's Day span can begin at byte zero and have just
  # one field. Never let the upstream formatting loop jump backwards.
  $code = $code.Replace("if(tib_start>0)`t    tib_end=i+1;`n`t`telse`t`t    tib_start=i;",
                        "if (tib_start < 0) tib_start=i;`n`t`ttib_end=i+1;")
  if (!$code.Contains('if (tib_start < 0)') -or $code.Contains('sel(excl,')) {
    throw 'Unexpected ddate format layout'
  }
  # Avoid the REP MOVS generated for a local initializer on compact RTL.
  $code = $code.Replace('int cal[12]', 'static const int cal[12]')
  Set-Content -LiteralPath "$dir/ddate.c" -Value $code -NoNewline -Encoding ascii
  & clang @target -c "$pm/entry.s" -o $objects[0]
  if ($LASTEXITCODE) { throw 'Failed to assemble the Linux i386 entry' }
  foreach ($unit in $units) {
    $obj = Join-Path $dir ([IO.Path]::GetFileNameWithoutExtension($unit) + '.o')
    $objects += $obj
    & clang @target @flags -c $unit -o $obj
    if ($LASTEXITCODE) { throw "Compilation failed: $unit" }
  }
  & $linker @ldFlags -m elf_i386 -static --gc-sections --fatal-warnings --image-base=0x100000 -e _start -o "$dir/ddate.elf" @objects
  if ($LASTEXITCODE) { throw 'ddate link failed' }
  $assembly = & objdump -d -Mintel "$dir/ddate.elf"
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    $assembly | Select-String '\s(rep(n?z)?|bt|bsf|bsr)\s' -Context 2,1
    throw 'Invalid ELF or unsupported compact instruction in ddate'
  }
  Copy-Item -LiteralPath "$dir/ddate.elf" -Destination $Output
} finally {
  foreach ($file in ($objects + $generated)) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
