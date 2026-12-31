# Upload through the existing Xilian-32 ROM, or reconnect to a running console.
param(
  [Parameter(Mandatory)][string]$Port,
  [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch',
  [switch]$Attach,
  [switch]$Test,
  [switch]$Int80,
  [switch]$Idt,
  [switch]$CheckSD,
  [ValidateSet('Menu','TUI','GUI')][string]$Desktop,
  [switch]$Mirror,
  [switch]$ShellOnly,
  [ValidatePattern('\A[0-9]{4}\z')][string]$RestoreEnv
)
$ErrorActionPreference = 'Stop'
if ($Mirror -and !$Desktop) { $Desktop = 'Menu' }
if ($Desktop -and $ShellOnly) { throw 'The shell-only build has no desktop' }
if ($Desktop -and $Test) { throw 'Choose either -Desktop or -Test' }
if ($CheckSD -and !$Test) { throw 'Use -CheckSD with -Test' }
$envOptions = @{}
if ($PSBoundParameters.ContainsKey('RestoreEnv')) { $envOptions.RestoreEnv = $RestoreEnv }
if ($RestoreEnv -and $Attach) { throw '-RestoreEnv is a build option and cannot change a running kernel' }
if (!$Attach) {
  $image = & "$PSScriptRoot/build.ps1" -Hardware $Hardware -ShellOnly:$ShellOnly @envOptions
  & pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $image -Mode32
  if ($LASTEXITCODE) { throw 'Upload failed' }
}
$uart = [IO.Ports.SerialPort]::new($Port,562500,'None',8,'One')
function Read-XosLine([string]$Label) {
  if (![Console]::IsInputRedirected) { return (Read-Host $Label) }
  # Read-Host can return endless empty lines at the end of a pipeline.
  $text = [Console]::ReadLine()
  if ($null -ne $text -and $Label -eq 'xos>') { Write-Host $text }
  return $text
}
function Invoke-XosCommand([string]$Line) {
  # Large static executables and SD boot both include sector reads and SDRAM copies.
  $uart.ReadTimeout = if ($Line -cmatch '^(xenv|xaur) ') { 600000 }
  elseif ($Line -cin @('sdboot','ui launch') -or $Line -cmatch '^(run|linux|pacman) ') { 120000 } else { 15000 }
  # The XL33 loader enables a 16-byte FIFO. Fit one key command plus
  # its terminator in one burst. Longer lines keep the conservative pacing.
  if ($Line.StartsWith('ui ') -and $Line.Length -lt 16) {
    $uart.Write($Line + [char]13)
  } else {
    foreach ($ch in $Line.ToCharArray()) {
      $uart.Write([string]$ch)
      Start-Sleep -Milliseconds 2
    }
    $uart.Write([string][char]13)
  }
  if ($Line -ceq 'halt') {
    return $uart.ReadTo("XL32 READY`r`n").Trim()
  }
  if ($uart.ReadTo("`r`n") -cne '') { throw 'Unexpected command prefix' }
  $reply = ''
  while ($true) {
    $reply += $uart.ReadTo([string][char]30)
    $kind = $uart.ReadTo('> ')
    if ($kind -ceq 'xos') { return ($reply -creplace "\r\n$", '') }
    if ($kind -cne 'read') { throw "Unexpected prompt: $kind" }
    if ($reply) { Write-Host -NoNewline $reply; $reply = '' }
    do {
      $inputLine = Read-XosLine 'stdin'
      if ($null -eq $inputLine) { break }
      if ($inputLine.Length -le 63 -and $inputLine -cnotmatch '[^ -~]') { break }
      Write-Warning 'Expected up to 63 printable ASCII characters'
    } while ($true)
    if ($null -eq $inputLine) {
      $uart.Write([string][char]4)
      continue
    }
    foreach ($ch in $inputLine.ToCharArray()) {
      $uart.Write([string]$ch)
      Start-Sleep -Milliseconds 2
    }
    $uart.Write("`r")
  }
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
  if ($RestoreEnv) {
    # The SD read may still be running. A short request fits in the UART FIFO.
    # Drain any partial boot banner before taking the first command response.
    $uart.ReadTimeout = 600000
    $uart.Write("info`r")
    for ($attempt = 0; $attempt -lt 2; $attempt++) {
      $reply = $uart.ReadTo(([string][char]30 + 'xos> ')).Trim()
      if ($reply -clike 'XilianOS 0.3-dev | *') { break }
      if ($reply) { Write-Host $reply }
    }
    if ($attempt -eq 2) { throw 'Expected info after SD restore' }
  } else {
    $null = Invoke-XosCommand ''
  }
  $info = Invoke-XosCommand 'info'
  $legacy = $Attach -and !$Test -and $info -ceq 'XilianOS 0.2 | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM'
  if ($legacy) {
    Write-Host 'Flash version 0.2: use halt, then boot without -Attach for ELF support.'
  } elseif ($info -cne 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM') {
    throw "Unexpected kernel: $info"
  }
  Write-Output $info
  if ($Test) {
    $expectedHelp = "help  info  sd  sdboot  ls [PATH]  cat PATH  run PATH [ARGS]  linux PATH [ARGS]  put TEXT  get  halt`r`npwd  cd [PATH|-]  mounts  mkdir PATH  rmdir PATH  rm PATH  write PATH TEXT  append PATH TEXT  cp SRC DST  save /ram/SRC NAME.EXT`r`nscreen info|test|demo|dump  clear  cursor X Y  color FG BG`r`nfb demo|show|text|test|dump  run :fb  linux :fb"
    if (!$ShellOnly) { $expectedHelp += "`r`nui menu|tui|gui|toggle|home|prev|next|open|back|refresh|note TEXT|status|exit" }
    # Earlier 0.3 HD installations use the same banner without cwd support.
    if ($Attach -and (Invoke-XosCommand 'pwd') -ceq 'Unknown command') {
      $expectedHelp = $expectedHelp.Replace('pwd  cd [PATH|-]  mounts', 'mounts')
    }
    if (!$ShellOnly -and (!$Attach -or (Invoke-XosCommand 'xpm') -cne 'Unknown command')) {
      $expectedHelp += "`r`nxpm -Ss [TERM] | -Q [NAME] | -S NAME | -R NAME"
    }
    if (!$ShellOnly -and (!$Attach -or (Invoke-XosCommand 'xenv') -cne 'Unknown command')) {
      $expectedHelp += "`r`nxenv save NNNN | xenv load NNNN"
    }
    if (!$Attach -or (Invoke-XosCommand 'wifi') -cne 'Unknown command') {
      $expectedHelp += "`r`nwifi loop|probe|status|ip"
    }
    Assert-XosReply 'help' $expectedHelp
    if ($RestoreEnv) {
      Assert-XosReply 'pacman -Qkk pacman' "pacman: 2 total files, 0 altered files`r`nExit 0"
    }
    if (!$Attach -and !$RestoreEnv) {
      Assert-XosReply 'get' ''
      Assert-XosReply 'ls /ram' '(empty)'
      Assert-XosReply 'mkdir /ram/work' 'OK'
      Assert-XosReply 'write /ram/work/a Xilian' 'OK'
      Assert-XosReply 'append /ram/work/a OS' 'OK'
      Assert-XosReply 'ls /ram/work' '8 a'
      Assert-XosReply 'cat /ram/work/a' 'XilianOS'
      Assert-XosReply 'rmdir /ram/work' 'Directory not empty'
      Assert-XosReply 'write /ram/work/a new' 'OK'
      Assert-XosReply 'cat /ram/work/a' 'new'
      Assert-XosReply 'rm /ram/work/a' 'OK'
      Assert-XosReply 'rmdir /ram/work' 'OK'
      Assert-XosReply 'ls /ram' '(empty)'
    }
    Assert-XosReply 'put Cyrene' 'Stored in RAM'
    Assert-XosReply ('put ' + ('x' * 60)) 'Line too long'
    Assert-XosReply "gett`b" 'Cyrene'
    Assert-XosReply 'put xos> test' 'Stored in RAM'
    Assert-XosReply 'get' 'xos> test'
    Assert-XosReply 'invalid' 'Unknown command'
    Assert-XosReply 'cat' 'Usage: cat PATH'
    Assert-XosReply 'run' 'Usage: run PATH [ARG ...] (max 8 words)'
    Assert-XosReply 'linux' 'Usage: linux PATH [ARG ...] (max 8 words)'
    Assert-XosReply 'run :libc' "Xilian libc: 11 characters`r`nExit 0"
    if ($Idt) {
      Assert-XosReply 'run :idt' "IDT OK: INT3 INTO 80 81 FF`r`nExit 0"
    }
    if ($Int80 -or $Idt) {
      if (!$Attach -and !$RestoreEnv) {
        Assert-XosReply 'linux :memory /ram' "i386 memory OK`r`nExit 0"
        Assert-XosReply 'linux :files /ram' "i386 files OK`r`nExit 0"
        Assert-XosReply 'ls /ram' '(empty)'
      }
      Assert-XosReply 'linux :abi alpha "two words"' "i386 stack envp auxv regs errno OK`r`nExit 37"
      Assert-XosReply 'linux :abi wrong' 'Exit 11'
      Assert-XosReply 'linux :abi' "i386 stack envp auxv regs errno OK`r`nExit 37"
      Assert-XosReply 'run :int80' "INT 80h OK`r`nstderr`r`nbrk OK`r`nExit 42"
    }
    Assert-XosReply 'run :sys' "stderr`r`nbrk OK`r`nExit 42"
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
    if ($Desktop) {
      . "$PSScriptRoot/desktop.ps1"
      if ($Mirror) { . "$PSScriptRoot/mirror.ps1" }
      Invoke-XosDesktop $Desktop
    }
    Write-Host 'Type help for commands. Ctrl+C detaches.'
    if ($Desktop) { Write-Host 'Type ui, tui or gui to return to keyboard navigation.' }
    while ($true) {
      $line = Read-XosLine 'xos>'
      if ($null -eq $line) { break }
      if ($line -cmatch '[^ -~]') { Write-Warning 'Printable ASCII only'; continue }
      # Only the interactive bridge takes over keys. Plain attach stays line-based.
      if ($Desktop -and $line -cmatch '^(ui|tui|gui|ui (menu|tui|gui))$') {
        $mode = if ($line -ceq 'ui') { 'Menu' } else { $line -creplace '^ui ', '' }
        Invoke-XosDesktop $mode
        continue
      }
      Write-Output (Invoke-XosCommand $line)
      if ($line -ceq 'halt') { break }
    }
  }
} finally {
  $uart.Dispose()
}
