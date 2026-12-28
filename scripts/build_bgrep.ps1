# SPDX-License-Identifier: GPL-3.0-only
# Compile the reviewed bgrep translation units for XilianOS and Linux i386.
param([Parameter(Mandatory)][string]$Source, [string]$Output)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$port = "$root/ports/aur/bgrep"
if (!$Output) {
  $Output = "$root/build/bgrep.elf"
  if (Test-Path -LiteralPath $Output) {
    if ((Get-Item -LiteralPath $Output).Name -cne 'bgrep.elf') {
      throw 'Native BGREP.ELF already exists. Select another path with -Output.'
    }
  }
}

$dir = Join-Path $root ('build/obj_bgrep_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$generated = @("$dir/bgrep.h","$dir/bgrep.c","$dir/byte_pattern.c","$dir/print_output.c","$dir/bgrep.elf")
try {
  & python -I -B "$port/prepare.py" $Source $dir
  if ($LASTEXITCODE) { throw 'bgrep source verification or preparation failed' }
  $sources = @("$dir/bgrep.c","$dir/byte_pattern.c","$dir/print_output.c","$port/compat.c")
  & python -I -B "$root/scripts/xos_cc.py" --freestanding -Werror --retain bgrep_license `
      -I $dir -I $port -o "$dir/bgrep.elf" @sources
  if ($LASTEXITCODE) { throw 'bgrep compilation or ELF verification failed' }
  Copy-Item -LiteralPath "$dir/bgrep.elf" -Destination $Output
} finally {
  foreach ($file in $generated) {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
  }
  if (!(Get-ChildItem -LiteralPath $dir -Force)) { Remove-Item -LiteralPath $dir }
}
Write-Output (Resolve-Path -LiteralPath $Output).Path
