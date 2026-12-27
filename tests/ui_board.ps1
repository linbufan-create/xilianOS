# Check the live desktop without creating or reading regular files.
param([Parameter(Mandatory)][string]$Port, [switch]$CheckSD)
$ErrorActionPreference = 'Stop'
$boot = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts/boot.ps1'
function Test-DesktopKeys([string]$Mode, [string[]]$Keys, [string[]]$Expected) {
  $lines = @($Keys | & pwsh -NoProfile -File $boot -Port $Port -Attach -Desktop $Mode)
  if ($LASTEXITCODE -or $lines -cmatch 'FAIL|XL32 FAULT|Unknown command') {
    throw "Desktop transport failed: $lines"
  }
  $status = @($lines -cmatch '^UI ')
  if ($status.Count -ne $Expected.Count) { throw "Unexpected sequence: $status" }
  for ($i = 0; $i -lt $status.Count; $i++) {
    if ($status[$i] -cnotmatch ('^' + $Expected[$i] + '$')) {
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
  'UI TUI Home Files', 'UI TUI Volumes /ram', 'UI TUI Volumes /dev', 'UI TUI Folder 1/2',
  'UI TUI Folder 1/2 - Device info only', 'UI TUI Volumes /dev', 'UI TUI Home Files',
  'UI TUI Home Notes', 'UI TUI Notes( - No note yet)?', 'UI TUI Home Notes',
  'UI TUI Home System', 'UI TUI System', 'UI TUI Home System', 'UI TUI Home Shell', 'UI Shell')
if ($CheckSD) {
  Test-DesktopKeys 'TUI' @('Enter','S','Enter','R','Q') @(
    'UI TUI Home Files', 'UI TUI Volumes /ram', 'UI TUI Volumes /sd',
    'UI TUI Folder (0/0 - Empty folder|1/([1-9]|[1-5][0-9]|6[0-4])( - First 64 entries)?)',
    'UI TUI Folder (0/0 - Empty folder|1/([1-9]|[1-5][0-9]|6[0-4])( - First 64 entries)?)',
    'UI Shell')
}
Write-Output 'XILIANOS UI BOARD PASS'
