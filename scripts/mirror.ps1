# Only the PowerShell bridge opens the UART. Tk gets validated frames over pipes.
. "$PSScriptRoot/snapshot.ps1"

function Stop-XosMirror([Diagnostics.Process]$Viewer) {
  try {
    $Viewer.StandardInput.Close()
    if (!$Viewer.WaitForExit(3000)) { $Viewer.Kill() }
  } finally {
    $Viewer.Dispose()
  }
}

function Start-XosMirror([string]$HardwareRoot) {
  $start = [Diagnostics.ProcessStartInfo]::new()
  $start.FileName = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
  $start.UseShellExecute = $false
  $start.CreateNoWindow = $true
  $start.RedirectStandardInput = $true
  $start.RedirectStandardOutput = $true
  $start.ArgumentList.Add('-B')
  $start.ArgumentList.Add("$PSScriptRoot/mirror.py")
  $start.ArgumentList.Add((Resolve-Path -LiteralPath $HardwareRoot).Path)
  if ([Console]::IsInputRedirected) { $start.ArgumentList.Add('--check') }
  $child = [Diagnostics.Process]::Start($start)
  try {
    $hello = $child.StandardOutput.ReadLineAsync()
    if (!$hello.Wait(15000) -or $hello.Result -cne 'C2 READY') {
      throw 'Mirror failed. Check Python, Tk and the Xilian-32 hardware path.'
    }
    return $child
  } catch {
    Stop-XosMirror $child
    throw
  }
}

function Read-XosMirror([Diagnostics.Process]$Viewer, [string]$Status) {
  # Refresh outside a directory can return the usage message. Query the
  # actual mode before deciding which video plane to fetch.
  if ($Status -cnotmatch '^UI (Menu|TUI|GUI) ') { $Status = Invoke-XosCommand 'ui status' }
  if ($Status -cnotmatch '^UI (Menu|TUI|GUI) [ -~]+$') { throw "Unexpected view: $Status" }
  $pixels = $Status.StartsWith('UI GUI ')
  $tag = if ($pixels) { 'P' } else { 'T' }
  $cmd = if ($pixels) { 'fb dump' } else { 'screen dump' }
  $dump = Invoke-XosCommand $cmd
  $bytes = ConvertFrom-XosSnapshot ($dump -split "\r\n") $tag
  $Viewer.StandardInput.WriteLine("$tag $([Convert]::ToBase64String($bytes)) $Status")
  $Viewer.StandardInput.Flush()
  $key = $Viewer.StandardOutput.ReadLine()
  if (!$key) { throw 'The mirror closed before sending a response.' }
  if ([Console]::IsInputRedirected) {
    if ($key -cnotmatch '^C2 [0-9a-f]{64}$') { throw "Unexpected frame digest: $key" }
    Write-Host $key
    return
  }
  return $key
}
