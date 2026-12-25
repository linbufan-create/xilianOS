# Upload through the existing Xilian-32 ROM, or reconnect to a running console.
param(
  [Parameter(Mandatory)][string]$Port,
  [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch',
  [switch]$Attach,
  [switch]$Test,
  [switch]$CheckSD
)
$ErrorActionPreference = 'Stop'
if ($CheckSD -and !$Test) { throw 'Use -CheckSD with -Test' }
if (!$Attach) {
  $image = & "$PSScriptRoot/build.ps1" -Hardware $Hardware
  & pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $image -Mode32
  if ($LASTEXITCODE) { throw 'Upload failed' }
}
$uart = [IO.Ports.SerialPort]::new($Port,562500,'None',8,'One')
function Invoke-XosCommand([string]$Line) {
  # Pace the short UART FIFO, especially for pasted text.
  foreach ($ch in $Line.ToCharArray()) {
    $uart.Write([string]$ch)
    Start-Sleep -Milliseconds 2
  }
  $uart.Write("`r")
  if ($Line -ceq 'halt') {
    return $uart.ReadTo("XL32 READY`r`n").Trim()
  }
  if ($uart.ReadTo("`r`n") -cne '') { throw 'Unexpected command prefix' }
  $prompt = [char]30 + "xos> "
  if (!$Line) { return $uart.ReadTo($prompt) }
  return $uart.ReadTo("`r`n$prompt")
}
function Assert-XosReply([string]$Line, [string]$Expected) {
  $reply = Invoke-XosCommand $Line
  if ($reply -cne $Expected) { throw "[$Line] expected [$Expected], got [$reply]" }
  Write-Output "ok $Line -> $reply"
}
try {
  $uart.ReadTimeout = 15000
  $uart.WriteTimeout = 2000
  $uart.Open()
  Start-Sleep -Milliseconds 200
  $uart.DiscardInBuffer()
  $null = Invoke-XosCommand ''
  $info = Invoke-XosCommand 'info'
  $legacy = $Attach -and !$Test -and $info -ceq 'XilianOS 0.2 | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM'
  if ($legacy) {
    Write-Host 'Flash version 0.2: use halt, then boot without -Attach for ELF support.'
  } elseif ($info -cne 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM') {
    throw "Unexpected kernel: $info"
  }
  Write-Output $info
  if ($Test) {
    Assert-XosReply 'help' 'help  info  sd  ls [PATH]  cat PATH  run PATH [ARGS]  put TEXT  get  halt'
    if (!$Attach) { Assert-XosReply 'get' '' }
    Assert-XosReply 'put Cyrene' 'Stored in RAM'
    Assert-XosReply ('put ' + ('x' * 60)) 'Line too long'
    Assert-XosReply "gett`b" 'Cyrene'
    Assert-XosReply 'put xos> test' 'Stored in RAM'
    Assert-XosReply 'get' 'xos> test'
    Assert-XosReply 'invalid' 'Unknown command'
    Assert-XosReply 'cat' 'Usage: cat PATH'
    Assert-XosReply 'run' 'Usage: run PATH [ARG ...] (max 8 words)'
    Assert-XosReply 'run :demo test' "Hello from ELF32 test`r`nExit 0"
    Assert-XosReply 'run :demo "two words"' "Hello from ELF32 two words`r`nExit 0"
    Assert-XosReply 'get' 'xos> test'
    if ($CheckSD) {
      $status = Invoke-XosCommand 'sd'
      if ($status -cnotmatch '^SD LBA0: 512 bytes, CRC OK \(read only\)\r\n(MBR p[1-4]|Superfloppy) FAT32 LBA=\d+ sectors=\d+$') {
        throw "Mount failed: $status"
      }
      Write-Output $status
      $listing = Invoke-XosCommand 'ls'
      if ($listing -cnotmatch '^(\(empty\)|(<DIR>|\d+) )' -or $listing.Contains('Filesystem read failed')) {
        throw 'Directory read failed'
      }
      Write-Output 'ok ls'
      Assert-XosReply 'cat /XOS|INVALID' 'Invalid path'
    }
    Assert-XosReply 'halt' "Returning to ROM`r`nXL32 DONE"
    Write-Output 'XILIANOS BOOT PASS'
  } else {
    Write-Host 'Type help for commands. Ctrl+C detaches.'
    while ($true) {
      $line = Read-Host 'xos>'
      if ($line -cmatch '[^ -~]') { Write-Warning 'Printable ASCII only'; continue }
      Write-Output (Invoke-XosCommand $line)
      if ($line -ceq 'halt') { break }
    }
  }
} finally {
  $uart.Dispose()
}
