# No FPGA or serial port required.
param([string]$WideOut)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root/build" | Out-Null
. "$PSScriptRoot/video_sources.ps1"
$exe = "$root/build/test_ui.exe"
$ui = @("$root/kernel/ui/model.c", "$root/kernel/ui/tui.c", "$root/kernel/ui/gui.c", "$root/kernel/ui/wide.c", "$root/kernel/ui/pixels.c", "$root/kernel/ui/sky.c")
& gcc @videoSources @ui -std=c11 -DXOS_HOST_TEST -O2 -Wall -Wextra -Werror "$root/tests/ui.c" "$root/kernel/vfs.c" "$root/kernel/ramfs.c" -o $exe
if ($LASTEXITCODE) { throw 'UI host compile failed' }
if ($WideOut) {
  $dir = New-Item -ItemType Directory -Path $WideOut -Force
  & $exe $dir.FullName
} else {
  & $exe
}
if ($LASTEXITCODE) { throw 'UI host tests failed' }
