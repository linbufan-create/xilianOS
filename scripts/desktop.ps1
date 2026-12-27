# Used by boot.ps1 after the UART handshake. Input is one key per round trip.
function Invoke-XosDesktop([string]$Mode) {
  $keys = @{
    UpArrow='prev'; LeftArrow='prev'; W='prev'; A='prev'
    DownArrow='next'; RightArrow='next'; S='next'; D='next'
    Enter='open'; Spacebar='open'; Backspace='back'; Escape='back'
    Home='home'; R='refresh'; Q='exit'
  }
  $response = Invoke-XosCommand ("ui " + $Mode.ToLowerInvariant())
  if ($response -cnotlike 'UI TUI *') { throw "Cannot start desktop: $response" }
  Write-Host 'Arrows/WASD move, Enter opens, Esc goes back, Home returns, R refreshes, E edits the RAM note, Q exits.'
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
