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
  $appKeys = @{
    Home='APP FIRST'; End='APP LAST'; PageUp='APP PAGEUP'; PageDown='APP PAGEDOWN'; Insert='APP PIN'
    'Ctrl+UpArrow'='APP PINUP'; 'Ctrl+DownArrow'='APP PINDOWN'
    Tab='APP FAVORITES'; 'Ctrl+R'='APP RECENT'; Delete='APP FORGET'
  }
  $argPattern = '^[A-Za-z0-9._+/-]+(?: [A-Za-z0-9._+/-]+){0,6}\z'
  $localTasks = $false
  $response = Invoke-XosCommand ("ui " + $Mode.ToLowerInvariant())
  if ($response -cnotmatch '^UI (Menu|TUI|GUI) ') { throw "Cannot start desktop: $response" }
  Write-Host 'HD applications: F9 opens, F11 searches, Home/End or PgUp/PgDn move, Insert pins or unpins, Tab switches All/Favorites, Ctrl+Up/Down reorders unfiltered Favorites, Ctrl+R switches All/Recent, Delete then Y clears Recent, Esc cancels. F11 edits arguments on supported reviews. F10 runs a reviewed program. Enter returns from output, F12 recalls it.'
  Write-Host '1 TUI, 2 GUI, 3 or Q shell. F1 Files, F2 Notes, F3 System. HD: F4 Show Desktop, F5 Switch task, F6 Maximize/Restore, F7/F8 Snap left/right. Arrows/WASD move, Enter opens, Esc goes back, Tab toggles, M selects, Home returns, R refreshes, E edits the RAM note.'
  while ($true) {
    Write-Output $response
    if ($response -ceq 'UI Shell') { break }
    $key = $null
    if ($Viewer) { $key = Read-XosMirror $Viewer $response -LocalTasks:$localTasks }
    if ([Console]::IsInputRedirected) {
      $key = [Console]::ReadLine()
      if ($null -eq $key) { return }
    } elseif (!$Viewer) {
      $pressed = [Console]::ReadKey($true)
      $key = $pressed.Key.ToString()
      if ($key -ceq 'R' -and $pressed.Modifiers) {
        if ($pressed.Modifiers -ne [ConsoleModifiers]::Control) { continue }
        $key = 'Ctrl+R'
      }
      if ($key -cin 'UpArrow','DownArrow' -and $pressed.Modifiers -and $response.StartsWith('UI GUI Apps ')) {
        if ($pressed.Modifiers -ne [ConsoleModifiers]::Control) { continue }
        $key = 'Ctrl+' + $key
      }
      if ($pressed.Modifiers -and ($key -cin 'Insert','Delete','Y' -or
          ($key -ceq 'Tab' -and $response.StartsWith('UI GUI Apps ')))) { continue }
    }
    $apps = $response -cmatch '^UI GUI Apps ([0-9]{1,2})/([0-9]{1,2})( Pinned| Recent)? \[HD\]\z'
    if ($apps) {
      $index, $count = [int]$Matches[1], [int]$Matches[2]
      $apps = ($index -le $count -and ($index -or !$count) -and $count -le 67 -and
               (!$Matches[3] -or $count -le 8))
    }
    $forget = $response -ceq 'UI GUI Clear Recent [HD]'
    if (!$Viewer -and $forget -and $key -ceq 'Y') { $key = 'APP FORGET ALL' }
    $confirm = $response -cmatch '^UI GUI Confirm [A-Za-z0-9._+-]{1,22} \[HD\]\z'
    $editable = $response -cmatch '^(UI GUI Confirm [A-Za-z0-9._+-]{1,22}) (Invalid|Args)(?: (.{1,30}))? \[HD\]\z'
    $runnable = $confirm
    if ($editable) {
      $review, $modeTag, $text = $Matches[1], $Matches[2], $Matches[3]
      $editable = !$text -or ($modeTag -ceq 'Args' -and $text -cmatch $argPattern)
      $confirm = $editable
      $runnable = $editable -and $modeTag -ceq 'Args'
    }
    $output = $response -cmatch '^UI GUI Output [A-Za-z0-9._+-]{1,22} [1-6]/[1-6] \[HD\]\z'
    if (!$Viewer -and ($apps -or $confirm -or $output) -and $appKeys.ContainsKey($key)) {
      $key = $appKeys[$key]
    }
    # The request and confirmation belong to different views. A repeated
    # Delete cannot confirm. Keep program launch and renderer keys separate.
    if ($forget) {
      if (!$localTasks -and $key -ceq 'APP FORGET ALL') {
        $response = Invoke-XosCommand 'ui forget all'
      } elseif ($key -cin 'Escape','Backspace') {
        $response = Invoke-XosCommand 'ui back'
      } elseif ($key -cin 'Q','3','D3','NumPad3') {
        $response = Invoke-XosCommand 'ui exit'
      }
      continue
    }
    if ($key -cin 'APP PINUP','APP PINDOWN') {
      # The board also checks that the search is empty. Older status lines
      # do not distinguish a filtered Favorites list from the full one.
      if ($apps -and !$localTasks -and $response.EndsWith(' Pinned [HD]') -and
          (($key -ceq 'APP PINUP' -and $index -gt 1) -or ($key -ceq 'APP PINDOWN' -and $index -lt $count))) {
        $response = Invoke-XosCommand ('ui ' + $key.Substring(4).ToLowerInvariant())
        if ($response.StartsWith('Use ui menu|') -or $response -ceq 'Unknown command') {
          $response = Invoke-XosCommand 'ui status'
        }
      }
      continue
    }
    if ($key -ceq 'APP FORGET') {
      if (!$localTasks -and $response -cmatch '^UI GUI Apps [1-8]/[1-8] Recent \[HD\]\z' -and $apps) {
        $response = Invoke-XosCommand 'ui forget'
        if ($response.StartsWith('Use ui menu|') -or $response -ceq 'Unknown command') {
          $response = Invoke-XosCommand 'ui status'
        }
      }
      continue
    }
    # Unscoped viewer input or a malformed overlay cannot switch renderers.
    if ($key -ceq 'Tab' -and $response -cmatch '^UI GUI (Apps|Confirm|Output) ') { continue }
    if ($Viewer -and $key -cmatch '^TASK (Files|Notes|System) (NEXT|PREV|CANCEL|SELECT)\z') {
      # A modifier release is only valid for the exact switcher frame read
      # by the viewer. Never translate this gesture into a generic Enter.
      $task, $action = $Matches[1], $Matches[2]
      if ($response -ceq "UI GUI Switcher $task [HD]") {
        $target = switch ($action) {
          'NEXT'   { 'next' }
          'PREV'   { 'prev' }
          'CANCEL' { 'back' }
          'SELECT' { $task.ToLowerInvariant() }
        }
        $response = Invoke-XosCommand "ui $target"
      }
    } elseif ($editable -and ($key -ceq 'F11' -or ($Viewer -and $key -cmatch '^ARGS( |\z)'))) {
      $value = if ($key -ceq 'F11') { Read-XosLine 'Arguments (7 words, 30 characters, blank clears)' }
               elseif ($key.Length -gt 4) { $key.Substring(5) } else { '' }
      if ($null -eq $value) { continue }
      # Do not forward malformed text or leave previous arguments armed.
      if (($value -and ($value.Length -gt 30 -or $value -cnotmatch $argPattern)) -or $key -ceq 'ARGS ') {
        $value = '?'
      }
      $suffix = if ($value) { " $value" } else { '' }
      $response = Invoke-XosCommand "ui args$suffix"
      # An old or mismatched reply must not enable an argument-free launch.
      if ($response -cne "$review Invalid [HD]" -and
          ($value -ceq '?' -or $response -cne "$review Args$suffix [HD]")) {
        throw 'Missing matching desktop argument review'
      }
    } elseif ($runnable -and $key -ceq 'F10') {
      $response = Invoke-XosCommand 'ui launch'
      # Only the final line is desktop state. Preserve earlier text, even if
      # a program printed a status-looking line. Older kernels return to Shell.
      $end = $response.LastIndexOf("`r`n",[StringComparison]::Ordinal)
      if ($end -ge 0) {
        $status = $response.Substring($end+2)
        if ($status -cne 'UI Shell' -and
            $status -cnotmatch '^UI GUI Output [A-Za-z0-9._+-]{1,22} [1-6]/[1-6] \[HD\]\z') {
          throw 'Missing desktop status after launch'
        }
        Write-Output $response.Substring(0,$end)
        $response = $status
      }
    } elseif ($key -cmatch '^APP (FIRST|LAST|PAGEUP|PAGEDOWN|PIN|FAVORITES|RECENT)\z') {
      # A list shortcut must never fall through to Home or open a result.
      if ($apps -and !$localTasks -and ($count -or $key -cin 'APP FAVORITES','APP RECENT')) {
        $response = Invoke-XosCommand ("ui " + $Matches[1].ToLowerInvariant())
        if ($response.StartsWith('Use ui menu|') -or $response -ceq 'Unknown command') {
          $response = Invoke-XosCommand 'ui status'
        }
      }
    } elseif ($apps -and ($key -ceq 'F11' -or ($Viewer -and $key -cmatch '^FIND( |\z)'))) {
      $value = if ($key -ceq 'F11') { Read-XosLine 'Filter by name (blank clears)' }
               elseif ($key.Length -gt 4) { $key.Substring(5) } else { '' }
      if ($null -eq $value) { continue }
      if ($value -cnotmatch '^[A-Za-z0-9._+-]{0,22}\z') {
        Write-Warning 'Use up to 22 letters, digits or . _ + -'
        continue
      }
      $response = Invoke-XosCommand ("ui find " + $value).TrimEnd()
    } elseif ($apps -and $Viewer -and $key -cmatch '^PICK ([1-4])\z') {
      $response = Invoke-XosCommand "ui pick $($Matches[1])"
    } elseif (($key -eq 'E' -or $key.StartsWith('NOTE ')) -and !$apps -and !$confirm -and !$output) {
      $value = if ($key -eq 'E') { Read-XosLine 'Note (1-55 ASCII characters, blank cancels)' }
               else { $key.Substring(5) }
      if (!$value) { continue }
      if ($value.Length -gt 55 -or $value -cmatch '[^ -~]') {
        Write-Warning 'Expected up to 55 printable ASCII characters'
        continue
      }
      $response = Invoke-XosCommand "ui note $value"
    } elseif ($key -in 'F4','F5','F6','F7','F8','F9','F12' -or ($Viewer -and $key -eq 'SHOW')) {
      $action = if ($key -eq 'F5') { 'ui switch' }
                elseif ($key -eq 'F6') { 'ui maximize' }
                elseif ($key -eq 'F7') { 'ui snap left' }
                elseif ($key -eq 'F8') { 'ui snap right' }
                elseif ($key -eq 'F9') { 'ui apps' }
                elseif ($key -eq 'F12') { 'ui output' }
                else { 'ui desktop' }
      $response = Invoke-XosCommand $action
      # Older panels used the screen button for Home. Ignore unsupported keys.
      if ($response.StartsWith('Use ui menu|')) {
        if ($key -eq 'F5') { $localTasks = $true }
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
