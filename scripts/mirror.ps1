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

function Get-XosMirrorFrame([string]$Status, [switch]$LocalTasks) {
  # Refresh outside a directory can return the usage message. Query the
  # actual mode before deciding which video plane to fetch.
  if ($Status -cnotmatch '^UI (Menu|TUI|GUI) ') { $Status = Invoke-XosCommand 'ui status' }
  if ($Status -cnotmatch '^UI (Menu|TUI|GUI) [ -~]+\z') { throw "Unexpected view: $Status" }
  if ($Status -cmatch '^UI GUI .+ \[HD\]\z') {
    $tag, $cmd = 'W', 'ui dump'
  } elseif ($Status.StartsWith('UI GUI ')) {
    $tag, $cmd = 'P', 'fb dump'
  } else {
    $tag, $cmd = 'T', 'screen dump'
  }
  $dump = Invoke-XosCommand $cmd
  $bytes = ConvertFrom-XosSnapshot ($dump -split "\r\n") $tag
  # W0 is a viewer capability hint. The board always sends a W snapshot.
  if ($tag -ceq 'W' -and $LocalTasks) { $tag = 'W0' }
  return "$tag $([Convert]::ToBase64String($bytes)) $Status"
}

function Read-XosMirror([Diagnostics.Process]$Viewer, [string]$Status, [switch]$LocalTasks) {
  $Viewer.StandardInput.WriteLine((Get-XosMirrorFrame $Status -LocalTasks:$LocalTasks))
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
