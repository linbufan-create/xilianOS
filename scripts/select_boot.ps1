# Select the next paired boot over USB UART. Reconfigure only on explicit request.
# Reconfiguration discards the live SDRAM session. This script never programs Flash.
param(
  [Parameter(Mandatory)][string]$Port,
  [ValidateSet('Auto','Recovery','DesktopB','SD','UART')][string]$Source = 'Auto',
  [switch]$Reconfigure,
  [string]$Programmer,
  [ValidateRange(5,600)][int]$TimeoutSeconds = 60
)
$ErrorActionPreference = 'Stop'
if ($Reconfigure -and !$Programmer) {
  $cli = Get-Command programmer_cli.exe -CommandType Application -ErrorAction SilentlyContinue
  if ($cli) {
    $Programmer = $cli.Source
  } else {
    $Programmer = 'C:\Tools\Gowin_Education\Gowin_V1.9.11.03_Education_x64\Programmer\bin\programmer_cli.exe'
    if (!(Test-Path -LiteralPath $Programmer -PathType Leaf)) {
      throw 'Set -Programmer to the Gowin programmer_cli.exe path'
    }
  }
}
$key = @{Auto=''; Recovery='A'; DesktopB='B'; SD='S'; UART='U'}[$Source]
$uart = [IO.Ports.SerialPort]::new($Port,562500,'None',8,'One')
try {
  $uart.Open()
  $uart.WriteTimeout = 2000
  $uart.DiscardInBuffer()
  if ($Reconfigure) {
    $id = & $Programmer -d GW2AR-18C -r 0 2>&1 | Out-String
    if ($LASTEXITCODE -or !$id.Contains('GW2AR-18C(0x0000081B)')) {
      throw "Expected Tang Nano 20K target. $id"
    }
    & $Programmer -d GW2AR-18C -r 1
    if ($LASTEXITCODE) { throw 'Reconfigure failed' }
  } else {
    Write-Host 'Listening. Reload the paired FPGA configuration with USB connected.'
  }
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $reply = ''
  $seen = $false
  do {
    $reply += $uart.ReadExisting()
    if (!$seen -and $reply.Contains('XOS SPI PAIR')) {
      $seen = $true
      if ($key) { $uart.Write($key) }
    }
    if ($reply.Contains('XL32 READY') -or $reply.Contains('xos> ')) { break }
    if ($reply.Length -gt 4096) { throw 'Unexpected serial stream' }
    Start-Sleep -Milliseconds 10
  } while ($clock.Elapsed.TotalSeconds -lt $TimeoutSeconds)
  Write-Output $reply
  if (!$seen) { throw 'Did not see the paired boot banner' }
  $success = switch ($Source) {
    'DesktopB' { $reply.Contains('SPI B XOS1 CRC OK') -and $reply.Contains('xos> ') }
    'Recovery' { $reply.Contains('SPI A XOS1 CRC OK') -and $reply.Contains('xos> ') }
    'SD'       { $reply.Contains('XOS SD BOOT') -and $reply.Contains('xos> ') }
    'UART'     { $reply.Contains('XL32 READY') }
    'Auto'     { $reply.Contains('xos> ') -or $reply.Contains('XL32 READY') }
  }
  if (!$success) { throw "Did not reach requested boot target $Source" }
} finally {
  $uart.Dispose()
}
