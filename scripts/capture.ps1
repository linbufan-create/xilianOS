# Read C2 video RAM or the packed wide desktop shadow from a running kernel.
# Optional replay uses the hardware repository's own RTL scanout.
param([Parameter(Mandatory)][string]$Port,
      [ValidateSet('Text','Pixels','Wide')][string]$Plane = 'Text',
      [switch]$Demo, [switch]$Render,
      [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pixels = $Plane -eq 'Pixels'
$wide = $Plane -eq 'Wide'
if ($Demo -and $wide) { throw 'Select the wide GUI before capturing it without -Demo' }
$tag = if ($wide) { 'W' } elseif ($pixels) { 'P' } else { 'T' }
$cmd = if ($wide) { 'ui dump' } elseif ($pixels) { 'fb dump' } else { 'screen dump' }
$commands = @()
if ($Demo) {
  if ($pixels) { $commands += 'run :fb' } else { $commands += 'screen demo' }
}
$commands += $cmd
$lines = @($commands | & pwsh -NoProfile -File "$PSScriptRoot/boot.ps1" -Attach -Port $Port)
if ($LASTEXITCODE) { throw 'Snapshot transport failed' }
. "$PSScriptRoot/snapshot.ps1"
$start = [Array]::IndexOf($lines, "XOSRAM1 $tag")
if ($start -lt 0) { throw 'Missing C2 readback. Check screen info and initialize the selected plane.' }
if ($Demo -and $pixels -and $lines -cnotcontains 'libc fb0 OK - use fb show') {
  throw 'Framebuffer application failed'
}
$bytes = ConvertFrom-XosSnapshot $lines[$start..($lines.Count-1)] $tag
$out = Join-Path $root ('build/capture_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $out | Out-Null
$bin = Join-Path $out "$Plane.bin"
[IO.File]::WriteAllBytes($bin, $bytes)
Write-Output $bin
if ($Render) {
  $script = if ($wide) { 'scripts/run_video_wide.ps1' } else { 'scripts/run_video.ps1' }
  $expected = if ($wide) { '*scanout-wide.ppm' } else { '*scanout.ppm' }
  $run = Join-Path $Hardware $script
  $result = @(& pwsh -NoProfile -File $run -Snapshot $bin)
  $result | Set-Content -Encoding utf8 -LiteralPath "$out/replay.log"
  if ($LASTEXITCODE -or $result[-1] -notlike $expected) {
    throw "RTL replay failed. See $out/replay.log"
  }
  $png = Join-Path $out "$Plane.png"
  & ffmpeg -v error -n -i $result[-1] -frames:v 1 $png
  if ($LASTEXITCODE -or !(Test-Path -LiteralPath $png)) { throw 'PNG conversion failed' }
  Write-Output $png
}
