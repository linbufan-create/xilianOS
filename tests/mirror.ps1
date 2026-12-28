# Test snapshot validation and Tk locally. A supplied port also runs the real desktop.
param([string]$Port, [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$Wide)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. "$root/scripts/mirror.ps1"
. "$root/scripts/desktop.ps1"

foreach ($row in 1..6) {
  if ((ConvertTo-XosPointerCommand "ROW $row") -cne "ui row $row") { throw "Bad row $row" }
}
foreach ($x in 0,1,9,10,21,99,100,108) {
  foreach ($y in 14,19,20,24,29,30,33) {
    if ((ConvertTo-XosPointerCommand "MOVE $x $y") -cne "ui move $x $y") {
      throw "Bad position $x $y"
    }
  }
}
foreach ($key in @('row 2','ROW 0','ROW 7','ROW 01','ROW 1 ','ROW  3',"ROW 3`n",
                   'MOVE 109 33','MOVE 0 13','MOVE 0 34','MOVE 03 24','MOVE +3 14',
                   'MOVE 0 14 ui exit',"MOVE 0 14`r`nhalt",'MOVE 1 014','move 1 20')) {
  if (ConvertTo-XosPointerCommand $key) { throw "Invalid pointer input accepted: $key" }
}

function Assert-RejectedSnapshot([string[]]$Lines, [string]$Tag = 'T') {
  try {
    $null = ConvertFrom-XosSnapshot $Lines $Tag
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
$packed = @('XOSRAM1 W') + (@('0' * 320) * 179) + @('0' * 316 + '1234') + @('END 00000286')
$decoded = ConvertFrom-XosSnapshot $packed W
if ($decoded.Length -ne 28800 -or $decoded[-2] -ne 18 -or $decoded[-1] -ne 52) {
  throw 'Invalid W buffer'
}
Assert-RejectedSnapshot $packed[0..180] W
Assert-RejectedSnapshot ($packed + @('END 00000286')) W
Assert-RejectedSnapshot $packed P
foreach ($pair in @(@(0,'XOSRAM1 P'),@(1,'0'*319),@(180,'0'*320),@(181,'END 00000000'))) {
  $bad = $packed.Clone()
  $bad[$pair[0]] = $pair[1]
  Assert-RejectedSnapshot $bad W
}

# Stand in for the shell, exercising the bridge without opening a serial port.
function Invoke-XosCommand([string]$Line) {
  if ($Line -ceq 'ui status') { return 'UI GUI Home Files [HD]' }
  if ($Line -ceq 'ui dump') { return $packed -join "`r`n" }
  if ($Line -ceq 'fb dump') {
    return (@('XOSRAM1 P') + (@('0' * 320) * 120) + @('END 00000000')) -join "`r`n"
  }
  if ($Line -ceq 'screen dump') { return $blank -join "`r`n" }
  throw "Unexpected command $Line"
}
foreach ($case in @(@('UI GUI Home Files','P',19200),@('UI GUI Home Files [HD]','W',28800),
                    @('UI GUI Folder 7/8 @108,33 [HD]','W',28800),
                    @('UI GUI Home Files [HD] other','P',19200),@('UI Menu GUI','T',4800),
                    @('UI TUI Home Files','T',4800),@('Usage','W',28800))) {
  $tag, $encoded, $status = (Get-XosMirrorFrame $case[0]) -split ' ',3
  $view = if ($case[0] -ceq 'Usage') { 'UI GUI Home Files [HD]' } else { $case[0] }
  if ($tag -cne $case[1] -or [Convert]::FromBase64String($encoded).Length -ne $case[2] -or
      $status -cne $view) {
    throw "Invalid mirror response for $($case[0])"
  }
}
if ((Get-XosMirrorFrame 'UI GUI Home Files [HD]' -LocalTasks) -cnotmatch '^W0 ' -or
    (Get-XosMirrorFrame 'UI GUI Home Files' -LocalTasks) -cnotmatch '^P ') {
  throw 'Unexpected legacy switcher metadata'
}
# Preserve program output verbatim. Only the final status controls the desktop.
# Exercise the keyboard and mirror protocols without a serial port.
$bridge = {
  $ErrorActionPreference = 'Stop'
  . ./scripts/desktop.ps1
  function Read-XosMirror {}
  function Read-XosLine { [Console]::ReadLine() }
  $trace = [Collections.Generic.List[string]]::new()
  function Invoke-XosCommand([string]$Line) {
    $trace.Add($Line)
    switch -CaseSensitive ($Line) {
      'ui gui'  { return 'UI GUI Apps 1/1 [HD]' }
      'ui open' { return 'UI GUI Confirm urlencode Args [HD]' }
      'ui args -f /ram/pm.conf' { return 'UI GUI Confirm urlencode Args -f /ram/pm.conf [HD]' }
      'ui args ?' { return 'UI GUI Confirm urlencode Invalid [HD]' }
      'ui args' { return 'UI GUI Confirm urlencode Args [HD]' }
      'ui args stale' { return 'UI GUI Confirm urlencode [HD]' }
      'ui launch' { return 'UI Shell' }
      default { throw "Unexpected bridge command $Line" }
    }
  }
  $null = Invoke-XosKeys GUI $true
  $null = Invoke-XosKeys GUI $null
  try {
    $null = Invoke-XosKeys GUI $true
    throw 'Stale review accepted'
  } catch {
    if ($_.Exception.Message -cne 'Missing matching desktop argument review') { throw }
  }
  $expected = 'ui gui,ui open,ui args -f /ram/pm.conf,ui args ?,ui args ?,ui args ?,ui args ?,ui args,ui launch,' +
              'ui gui,ui open,ui args -f /ram/pm.conf,ui launch,ui gui,ui open,ui args stale'
  if (($trace -join ',') -cne $expected) { throw "Argument trace: $trace" }
  Write-Output 'XILIANOS LAUNCH ARGUMENTS BRIDGE PASS'
}
$edits = @('ARGS ignore','F10','Enter','ARGS -f /ram/pm.conf','ARGS a  b','F10',
           'ARGS 1 2 3 4 5 6 7 8','F10',('ARGS ' + 'a'*31),'F10','ARGS ?','F10','ARGS','F10',
           'Enter','F11','-f /ram/pm.conf','F10','Enter','ARGS stale','F10')
Push-Location $root
try {
  $result = @($edits | & pwsh -NoProfile -Command $bridge.ToString())
  if ($LASTEXITCODE -or $result[-1] -cne 'XILIANOS LAUNCH ARGUMENTS BRIDGE PASS') {
    throw 'Launch arguments bridge failed'
  }
  Write-Output $result[-1]
} finally {
  Pop-Location
}
$events = @('F9','Enter','F10','Escape','F12','Escape','Q','F12','F9','Enter','F10')
$events += @('TASK Files SELECT','F5','TASK Notes CANCEL',
             'F5','TASK Notes PREV','TASK Files SELECT',
             'F5','TASK Notes NEXT','TASK Files SELECT','TASK System SELECT ',
             'TASK Shell SELECT','TASK System SELECT','F9','Enter','TASK Notes SELECT','Q',
             'F5','TASK Notes SELECT','Q')
$events += @('APP LAST','F9','APP PAGEDOWN','APP FIRST','APP LAST','APP PAGEUP',
             'APP pageup','APP PAGEUP ','Enter','APP FIRST','F10','APP PAGEDOWN','Escape','Home','Q',
             'F9','Home','End','PageUp','PageDown','Enter','Home','Escape','Home','Q',
             'F9','APP FIRST','APP LAST','APP PAGEUP','Q',
             'F5','F9','APP FIRST','APP LAST','APP PAGEUP','APP PAGEDOWN','Q')
$events += @('APP PIN','F9','APP PIN','APP pin','APP PIN ','Enter','APP PIN','F10','APP PIN','Q',
             'Insert','F9','Insert','Q','F9','APP PIN','Q','F5','F9','APP PIN','Q')
$events += @('APP FAVORITES','F9','APP PIN','APP favorites','APP FAVORITES ','Tab','APP FAVORITES',
             'Enter','APP FAVORITES','F10','APP FAVORITES','Q',
             'F9','Tab','Insert','Home','Tab','Escape','Tab','Q',
             'F9','APP FAVORITES','Q','F5','F9','APP FAVORITES','Q',
             'APP RECENT','F9','APP PIN','APP recent','APP RECENT ','APP RECENT',
             'Enter','APP RECENT','F10','APP RECENT','Q',
             'Ctrl+R','F9','Ctrl+R','Home','Insert','Ctrl+R','Escape','Q',
             'F9','APP RECENT','Q','F5','F9','APP RECENT','Q',
             'APP FORGET','F9','APP PIN','APP FORGET','APP RECENT','APP FORGET ALL',
             'APP FORGET','APP FORGET','Enter','F10','APP FORGET ALL ','APP forget all',
             'Y','APP FORGET ALL','APP FORGET ALL','APP FORGET','Q',
             'F9','Insert','Ctrl+R','Delete','Delete','Enter','Escape','Y','Q',
             'F9','Insert','Ctrl+R','Y','Delete','F10','Y','Y','Q',
             'F9','APP RECENT','APP FORGET','APP FORGET ALL','Q',
             'APP PINDOWN','F9','APP PINDOWN','APP FAVORITES','APP PINUP','APP pindown','APP PINDOWN ',
             'APP PINDOWN','APP PINDOWN','APP PINUP','Enter','APP PINDOWN','Q',
             'F9','Ctrl+DownArrow','Tab','Ctrl+UpArrow','Ctrl+DownArrow','Ctrl+DownArrow','Ctrl+UpArrow','Q',
             'F9','APP FAVORITES','APP PINDOWN','APP PINDOWN','Q',
             'F9','Tab','APP FAVORITES','APP RECENT','APP PINDOWN','Q','F9','Tab','Ctrl+R','Ctrl+DownArrow','Q')
$keys = @($events | & pwsh -NoProfile -File "$PSScriptRoot/desktop_keys.ps1")
if ($LASTEXITCODE -or $keys[-1] -cne 'XILIANOS DESKTOP KEYS PASS') { throw 'Desktop keys failed' }
if ($keys -cnotcontains 'XILIANOS FAVORITES ORDER BRIDGE PASS') { throw 'Favorites order tests missing' }
Write-Output 'XILIANOS FAVORITES ORDER BRIDGE PASS'
if ($keys -cnotcontains 'XILIANOS CLEAR RECENT BRIDGE PASS') { throw 'Clear Recent tests missing' }
Write-Output 'XILIANOS CLEAR RECENT BRIDGE PASS'
if ($keys -cnotcontains 'XILIANOS RECENT APPS BRIDGE PASS') { throw 'Recent apps tests missing' }
Write-Output 'XILIANOS RECENT APPS BRIDGE PASS'
if ($keys -cnotcontains 'XILIANOS FAVORITES VIEW BRIDGE PASS') { throw 'Favorites view tests missing' }
Write-Output 'XILIANOS FAVORITES VIEW BRIDGE PASS'
if ($keys -cnotcontains 'XILIANOS LAUNCHER BRIDGE PASS') { throw 'Launcher bridge tests missing' }
Write-Output 'XILIANOS LAUNCHER BRIDGE PASS'
$opts = @(if ($Wide) { '--wide' })
$ref = @(& python -B "$PSScriptRoot/mirror_host.py" $Hardware @opts)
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
$gui = if ($Wide) { 'UI GUI Home Files [HD]' } else { 'UI GUI Home Files' }
if ($LASTEXITCODE -or ($states -join ',') -cne "UI Menu TUI,UI TUI Home Files,$gui,UI TUI Home Files,UI Shell,UI Shell") {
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
