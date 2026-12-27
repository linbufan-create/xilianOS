# Used by boot.ps1 after the UART handshake. Input is one key per round trip.
function Invoke-XosDesktop([string]$Mode) {
  $viewer = $null
  try {
    if ($Mirror) { $viewer = Start-XosMirror $Hardware }
    Invoke-XosKeys $Mode $viewer
  } finally {
    if ($viewer) { Stop-XosMirror $viewer }
  }
}

# Only accept the canonical decimal coordinates and row numbers of the HD GUI.
function ConvertTo-XosPointerCommand([string]$Key, [switch]$Maximized) {
  if ($Key -cmatch '^ROW ([1-6])\z' -or ($Maximized -and $Key -cmatch '^ROW ([78])\z')) {
    return "ui row $($Matches[1])"
  }
  if (!$Maximized -and $Key -cmatch '^MOVE (0|[1-9][0-9]?|10[0-8]) (1[4-9]|2[0-9]|3[0-3])\z') {
    return "ui move $($Matches[1]) $($Matches[2])"
  }
}

function Invoke-XosKeys([string]$Mode, $Viewer) {
  $keys = @{
    UpArrow='prev'; LeftArrow='prev'; W='prev'; A='prev'
    DownArrow='next'; RightArrow='next'; S='next'; D='next'
    Enter='open'; Spacebar='open'; Backspace='back'; Escape='back'
    Home='home'; R='refresh'; Q='exit'; Tab='toggle'; T='tui'; G='gui'; M='menu'
    F1='files'; F2='notes'; F3='system'
    '1'='tui'; '2'='gui'; '3'='exit'
    D1='tui'; D2='gui'; D3='exit'; NumPad1='tui'; NumPad2='gui'; NumPad3='exit'
  }
  $response = Invoke-XosCommand ("ui " + $Mode.ToLowerInvariant())
  if ($response -cnotmatch '^UI (Menu|TUI|GUI) ') { throw "Cannot start desktop: $response" }
  Write-Host '1 TUI, 2 GUI, 3 or Q shell. F1 Files, F2 Notes, F3 System. HD: F4 Show Desktop, F5 Switch task, F6 Maximize/Restore, F7/F8 Snap left/right. Arrows/WASD move, Enter opens, Esc goes back, Tab toggles, M selects, Home returns, R refreshes, E edits the RAM note.'
  while ($true) {
    Write-Output $response
    if ($response -ceq 'UI Shell') { break }
    $key = $null
    if ($Viewer) { $key = Read-XosMirror $Viewer $response }
    if ([Console]::IsInputRedirected) {
      $key = [Console]::ReadLine()
      if ($null -eq $key) { return }
    } elseif (!$Viewer) {
      $key = [Console]::ReadKey($true).Key.ToString()
    }
    if ($key -eq 'E' -or $key.StartsWith('NOTE ')) {
      $value = if ($key -eq 'E') { Read-XosLine 'Note (1-55 ASCII characters, blank cancels)' }
               else { $key.Substring(5) }
      if (!$value) { continue }
      if ($value.Length -gt 55 -or $value -cmatch '[^ -~]') {
        Write-Warning 'Expected up to 55 printable ASCII characters'
        continue
      }
      $response = Invoke-XosCommand "ui note $value"
    } elseif ($key -in 'F4','F5','F6','F7','F8' -or ($Viewer -and $key -eq 'SHOW')) {
      $action = if ($key -eq 'F5') { 'ui switch' }
                elseif ($key -eq 'F6') { 'ui maximize' }
                elseif ($key -eq 'F7') { 'ui snap left' }
                elseif ($key -eq 'F8') { 'ui snap right' }
                else { 'ui desktop' }
      $response = Invoke-XosCommand $action
      # Older panels used the screen button for Home. Ignore unsupported keys.
      if ($response.StartsWith('Use ui menu|')) {
        $fallback = if ($key -eq 'SHOW') { 'ui home' } else { 'ui status' }
        $response = Invoke-XosCommand $fallback
      }
    } elseif ($keys.ContainsKey($key)) {
      $response = Invoke-XosCommand ("ui " + $keys[$key])
    } elseif ($Viewer) {
      $fullHeight = $response -cmatch ' @(max|(left|right)(\+(Files|Notes|System))?) \[HD\]\z'
      $command = ConvertTo-XosPointerCommand $key -Maximized:$fullHeight
      if ($command) { $response = Invoke-XosCommand $command }
    }
  }
}
