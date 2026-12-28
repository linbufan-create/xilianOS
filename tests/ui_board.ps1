# Check the live desktop without creating or reading regular files.
param([Parameter(Mandatory)][string]$Port, [switch]$CheckSD, [switch]$CheckPixels, [switch]$Wide,
      [switch]$LegacyDevices)
$ErrorActionPreference = 'Stop'
$devices = if ($LegacyDevices) { 2 } else { 5 }
$boot = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts/boot.ps1'
function Test-DesktopKeys([string]$Mode, [string[]]$Keys, [string[]]$Expected) {
  $lines = @($Keys | & pwsh -NoProfile -File $boot -Port $Port -Attach -Desktop $Mode)
  if ($LASTEXITCODE -or $lines -cmatch 'FAIL|XL32 FAULT|Unknown command') {
    throw "Desktop transport failed: $lines"
  }
  $status = @($lines -cmatch '^UI ')
  if ($status.Count -ne $Expected.Count) { throw "Unexpected sequence: $status" }
  for ($i = 0; $i -lt $status.Count; $i++) {
    $suffix = if ($Wide -and $Expected[$i].StartsWith('UI GUI ')) { ' \[HD\]' } else { '' }
    if ($status[$i] -cnotmatch ('^' + $Expected[$i] + $suffix + '$')) {
      throw "Step $i expected $($Expected[$i]), got $($status[$i])"
    }
    Write-Output $status[$i]
  }
}

# Start a fresh view without replacing RAMFS or the current note.
$off = @('ui exit' | & pwsh -NoProfile -File $boot -Port $Port -Attach)
if ($LASTEXITCODE -or $off -cnotcontains 'UI Shell') { throw 'Cannot reach the shell' }
Test-DesktopKeys 'TUI' @('Enter','UpArrow','Enter','Enter','Escape','Escape','DownArrow','Enter',
                         'Escape','DownArrow','Enter','Home','DownArrow','Enter') @(
  'UI TUI Home Files', 'UI TUI Volumes /ram', 'UI TUI Volumes /dev', "UI TUI Folder 1/$devices",
  "UI TUI Folder 1/$devices - Device info only", 'UI TUI Volumes /dev', 'UI TUI Home Files',
  'UI TUI Home Notes', 'UI TUI Notes( - No note yet)?', 'UI TUI Home Notes',
  'UI TUI Home System', 'UI TUI System', 'UI TUI Home System', 'UI TUI Home Shell', 'UI Shell')
if ($CheckSD) {
  Test-DesktopKeys 'TUI' @('Enter','S','Enter','R','Q') @(
    'UI TUI Home Files', 'UI TUI Volumes /ram', 'UI TUI Volumes /sd',
    'UI TUI Folder (0/0 - Empty folder|1/([1-9]|[1-5][0-9]|6[0-4])( - First 64 entries)?)',
    'UI TUI Folder (0/0 - Empty folder|1/([1-9]|[1-5][0-9]|6[0-4])( - First 64 entries)?)',
    'UI Shell')
}
Test-DesktopKeys 'Menu' @('DownArrow','Enter','Enter','Tab','Tab','UpArrow','Enter',
                          'Tab','DownArrow','Tab','Home','DownArrow','DownArrow','Enter','Q') @(
  'UI Menu TUI', 'UI Menu GUI', 'UI GUI Home Files', 'UI GUI Volumes /ram',
  'UI TUI Volumes /ram', 'UI GUI Volumes /ram', 'UI GUI Volumes /dev', "UI GUI Folder 1/$devices",
  "UI TUI Folder 1/$devices", "UI TUI Folder 2/$devices", "UI GUI Folder 2/$devices", 'UI GUI Home Files',
  'UI GUI Home Notes', 'UI GUI Home System', 'UI GUI System', 'UI Shell')
# Returning to the shell must keep the same serial session open. The two
# explicit status probes below must be answered by the kernel after exit.
Test-DesktopKeys 'Menu' @('D3','ui status','gui','Tab','Q','ui status',
                          'ui','2','M','1','Q') @(
  'UI Menu TUI', 'UI Shell', 'UI Shell', 'UI GUI Home Files', 'UI TUI Home Files',
  'UI Shell', 'UI Shell', 'UI Menu TUI', 'UI GUI Home Files', 'UI Menu GUI',
  'UI TUI Home Files', 'UI Shell')
if ($CheckPixels) {
  $capture = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts/capture.ps1'
  function Get-FrameHash([string[]]$Commands) {
    $reply = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
    $expected = if ($Wide) { 'UI GUI Home Files [HD]' } else { 'UI GUI Home Files' }
    $plane = if ($Wide) { 'Wide' } else { 'Pixels' }
    $size = if ($Wide) { 28800 } else { 19200 }
    if ($LASTEXITCODE -or $reply[-1] -cne $expected) { throw "Unexpected view: $reply" }
    $frame = & pwsh -NoProfile -File $capture -Port $Port -Plane $plane
    if ($LASTEXITCODE -or (Get-Item $frame).Length -ne $size) { throw 'Invalid frame' }
    return (Get-FileHash -LiteralPath $frame).Hash
  }
  $full = Get-FrameHash @('gui')
  $partial = Get-FrameHash @('ui next','ui prev')
  if ($full -ne $partial) { throw "Pixel mismatch: $full $partial" }
  Write-Output "Full and incremental frames match $full"
  $off = @('ui exit' | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $off -cnotcontains 'UI Shell') { throw 'UI exit failed' }
}
Write-Output 'XILIANOS UI BOARD PASS'
