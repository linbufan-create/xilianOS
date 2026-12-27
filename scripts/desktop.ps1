# Used by boot.ps1 after the UART handshake. Input is one key per round trip.
function Invoke-XosDesktop([string]$Mode) {
  $keys = @{
    UpArrow='prev'; LeftArrow='prev'; W='prev'; A='prev'
    DownArrow='next'; RightArrow='next'; S='next'; D='next'
    Enter='open'; Spacebar='open'; Backspace='back'; Escape='back'
    Home='home'; R='refresh'; Q='exit'; Tab='toggle'; T='tui'; G='gui'; M='menu'
    '1'='tui'; '2'='gui'; '3'='exit'
    D1='tui'; D2='gui'; D3='exit'; NumPad1='tui'; NumPad2='gui'; NumPad3='exit'
  }
  $response = Invoke-XosCommand ("ui " + $Mode.ToLowerInvariant())
  if ($response -cnotmatch '^UI (Menu|TUI|GUI) ') { throw "Cannot start desktop: $response" }
  Write-Host '1 TUI, 2 GUI, 3 or Q shell. Arrows/WASD move, Enter opens, Esc goes back, Tab toggles, M selects, Home returns, R refreshes, E edits the RAM note.'
  while ($true) {
    Write-Output $response
    if ($response -ceq 'UI Shell') { break }
    if ([Console]::IsInputRedirected) {
      $key = [Console]::ReadLine()
      if ($null -eq $key) { return }
    } else {
      $key = [Console]::ReadKey($true).Key.ToString()
    }
    if ($key -eq 'E') {
      $value = Read-XosLine 'Note (1-55 ASCII characters, blank cancels)'
      if (!$value) { continue }
      if ($value.Length -gt 55 -or $value -cmatch '[^ -~]') {
        Write-Warning 'Expected up to 55 printable ASCII characters'
        continue
      }
      $response = Invoke-XosCommand "ui note $value"
    } elseif ($keys.ContainsKey($key)) {
      $response = Invoke-XosCommand ("ui " + $keys[$key])
    }
  }
}
