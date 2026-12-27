# Test snapshot validation and Tk locally. A supplied port also runs the real desktop.
param([string]$Port, [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. "$root/scripts/snapshot.ps1"

function Assert-RejectedSnapshot([string[]]$Lines) {
  try {
    $null = ConvertFrom-XosSnapshot $Lines T
  } catch {
    if ($_.Exception.Message -match '^(Missing|Malformed|Snapshot checksum)') { return }
    throw
  }
  throw 'Invalid snapshot passed'
}

$blank = @('XOSRAM1 T') + (@('0' * 320) * 30) + @('END 00000000')
if ((ConvertFrom-XosSnapshot $blank T).Length -ne 4800) { throw 'Invalid T buffer' }
Assert-RejectedSnapshot $blank[0..30]
foreach ($pair in @(@(0,'XOSRAM1 P'),@(3,''),@(4,'F'*319),@(5,'Z'*320),@(31,'END 00000001'))) {
  $bad = $blank.Clone()
  $bad[$pair[0]] = $pair[1]
  Assert-RejectedSnapshot $bad
}
$ref = @(& python -B "$PSScriptRoot/mirror_host.py" $Hardware)
if ($LASTEXITCODE -or $ref.Count -ne 3 -or @($ref -cnotmatch '^[0-9a-f]{64}$').Count) {
  throw 'Mirror host checks failed'
}
Write-Output 'XILIANOS MIRROR HOST PASS'
if (!$Port) { return }

$boot = "$root/scripts/boot.ps1"
$off = @('ui exit' | & pwsh -NoProfile -File $boot -Port $Port -Attach)
if ($LASTEXITCODE -or $off -cnotcontains 'UI Shell') { throw 'Cannot reach shell' }
$lines = @('1','Tab','Tab','Q','ui status' | & pwsh -NoProfile -File $boot -Port $Port -Attach -Mirror -Hardware $Hardware)
$states = @($lines -cmatch '^UI ')
if ($LASTEXITCODE -or ($states -join ',') -cne 'UI Menu TUI,UI TUI Home Files,UI GUI Home Files,UI TUI Home Files,UI Shell,UI Shell') {
  throw "Unexpected mirror navigation: $lines"
}
$actual = @($lines -cmatch '^C2 ')
if ($actual.Count -ne 4) { throw "Expected four frames: $lines" }
$expected = $ref[0,1,2,1]
for ($i = 0; $i -lt $actual.Count; $i++) {
  if ($actual[$i] -cne "C2 $($expected[$i])") { throw "Frame $i differs from RTL: $($actual[$i])" }
  Write-Output "$($states[$i]) $($actual[$i])"
}
Write-Output 'XILIANOS MIRROR BOARD PASS'
