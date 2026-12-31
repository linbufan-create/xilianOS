# Use the upstream ChaN release, pinned before extracting any source.
param([switch]$Stage1, [switch]$ShortBootNames)
if ($ShortBootNames -and !$Stage1) { throw "Short boot names require -Stage1" }
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$zip = "$root/build/ff16.zip"
New-Item -ItemType Directory -Force "$root/build" | Out-Null
if (!(Test-Path $zip)) {
  Invoke-WebRequest 'https://elm-chan.org/fsw/ff/arc/ff16.zip' -OutFile $zip
}
if ((Get-FileHash $zip).Hash -ne '99F7DC1F7E095356E4A9E3DBE29959090D8B948AFE2BBC5441E52FDF4B85449E') {
  throw 'Unexpected FatFs R0.16 archive hash'
}
$src = if ($Stage1) { "$root/build/fatboot" } else { "$root/build/fatfs" }
New-Item -ItemType Directory -Force $src | Out-Null
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
try {
  foreach ($file in 'ff.c','ff.h','ffunicode.c','diskio.h','ffconf.h') {
    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry("source/$file"),"$src/$file",$true)
  }
} finally {
  $archive.Dispose()
}
$config = Get-Content "$src/ffconf.h" -Raw
$ro = [int]$Stage1.IsPresent
# The HD ROM opens only XOSHD.BIN and XOSBOOT.BIN in the root.
# Keep Unicode, directory and seek support in the running kernel.
$minimize = if ($ShortBootNames) { 3 } else { 0 }
$lfn = if ($ShortBootNames) { 0 } else { 1 }
foreach ($pair in "FF_FS_READONLY $ro",'FF_FS_NORTC 1','FF_FS_NOFSINFO 3',"FF_FS_MINIMIZE $minimize",'FF_CODE_PAGE 437',"FF_USE_LFN $lfn",'FF_FS_TINY 1') {
  $name,$value = $pair.Split(' ')
  $config = $config -replace "(?m)^#define\s+$name\s+\d+", "#define $name $value"
}
Set-Content "$src/ffconf.h" $config -Encoding ascii
# The freestanding SDK supplies memory functions, but no strchr declaration.
Set-Content "$src/module.c" -Encoding ascii -Value @(
  '#include <string.h>'
  'char *strchr(const char *, int);'
  '#include "ff.c"'
)
# Avoid clang replacing power-of-two division with BSF on the compact CPU.
$ff = Get-Content "$src/ff.c" -Raw -Encoding latin1
$div = '(tsect - sysect) / fs->csize'
if (!$ff.Contains($div)) { throw 'Unexpected FatFs mount code' }
$ff = $ff.Replace($div, '(tsect - sysect) / *(volatile WORD *)&fs->csize')
[IO.File]::WriteAllText("$src/ff.c", $ff, [Text.Encoding]::Latin1)
