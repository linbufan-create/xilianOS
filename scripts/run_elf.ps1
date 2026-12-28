#requires -Version 7.0
# SPDX-License-Identifier: GPL-3.0-only
# Run a trusted, non-interactive Linux i386 executable on an idle XilianOS shell.
# No reset or installation. The guest shares memory and privileges with the kernel.
# Example: ./scripts/run_elf.ps1 -Port COM4 -File build/ABI.ELF -Arguments 'alpha "two words"'
param(
  [Parameter(Mandatory)][string]$Port,
  [Parameter(Mandatory)][string]$File,
  [string]$Arguments = '',
  [ValidateRange(1,3600)][int]$TimeoutSeconds = 120,
  [switch]$GsTls,
  [switch]$SelfReloc
)
$ErrorActionPreference = 'Stop'

function Get-XosCrc32([byte[]]$Data) {
  # Reflected IEEE CRC-32. Positive Int64 values keep right shifts logical.
  $table = [long[]]::new(256)
  for ($i = 0; $i -lt 256; ++$i) {
    $c = $i
    for ($j = 0; $j -lt 8; ++$j) {
      if ($c -band 1) { $c = ($c -shr 1) -bxor 0xedb88320L }
      else { $c = $c -shr 1 }
    }
    $table[$i] = $c
  }
  $crc = 0xffffffffL
  foreach ($b in $Data) {
    $crc = ($crc -shr 8) -bxor $table[($crc -bxor $b) -band 255]
  }
  return $crc -bxor 0xffffffffL
}

function Assert-XosLine([string]$Expected) {
  $line = $uart.ReadTo("`r`n")
  if (!$line.Equals($Expected, [StringComparison]::Ordinal)) {
    throw "Expected [$Expected], got [$line]"
  }
}

function Send-XosCommand([string]$Line) {
  foreach ($ch in $Line.ToCharArray()) {
    $uart.Write([string]$ch)
    Start-Sleep -Milliseconds 2
  }
  $uart.Write("`r")
  Assert-XosLine ''
}

function Read-XosReply {
  $reply = $uart.ReadTo([string][char]30)
  $prompt = $uart.ReadTo('> ')
  if ($prompt -ceq 'read') { throw 'Guest requested stdin. Only non-interactive programs are supported.' }
  if (!$prompt.Equals('xos', [StringComparison]::Ordinal)) { throw "Unexpected prompt [$prompt]" }
  return $reply
}

$command = 'linux :uart'
if ($Arguments) { $command += ' ' + $Arguments }
if ($command.Length -gt 63 -or $command -cmatch '[^ -~]') {
  throw 'The complete linux :uart command must fit in 63 printable ASCII characters.'
}
# The shell counts :uart as argv[0]. A quoted word must end at a word boundary.
if ($Arguments -cnotmatch '^(?: *(?:"[^"]*"|[^ "][^ ]*)(?= |$)){0,7} *$') {
  throw 'Expected up to seven arguments. Use double quotes around words containing spaces.'
}

$item = Get-Item -LiteralPath $File
if ($item -isnot [IO.FileInfo] -or $item.Length -lt 52 -or $item.Length -gt 3145728) {
  throw 'Expected a regular ELF file of 52 to 3145728 bytes.'
}
$elf = [IO.File]::ReadAllBytes($item.FullName)
if ($elf.Length -ne $item.Length) { throw 'ELF file size changed while reading.' }
$kind = [BitConverter]::ToUInt16($elf,16)
if ([BitConverter]::ToString($elf,0,7) -cne '7F-45-4C-46-01-01-01' -or
    $elf[7] -notin @(0,3) -or $kind -notin @(2,3) -or
    [BitConverter]::ToUInt16($elf,18) -ne 3 -or [BitConverter]::ToUInt32($elf,20) -ne 1) {
  throw 'Expected a little-endian i386 ELF32 ET_EXEC or static PIE executable for Linux.'
}
# Reject unsupported formats before taking the port. The kernel checks load ranges and entry.
$phoff = [BitConverter]::ToUInt32($elf,28)
$phnum = [BitConverter]::ToUInt16($elf,44)
if ([BitConverter]::ToUInt16($elf,40) -ne 52 -or [BitConverter]::ToUInt16($elf,42) -ne 32 -or
    !$phnum -or $phnum -gt 16 -or $phoff -lt 52 -or $phoff + 32 * $phnum -gt $elf.Length) {
  throw 'Invalid ELF program table.'
}
$executable = $false
for ($i = 0; $i -lt $phnum; ++$i) {
  $ph = $phoff + 32 * $i
  $type = [BitConverter]::ToUInt32($elf,$ph)
  if ($type -eq 3 -or ($type -eq 7 -and !$GsTls) -or ($type -eq 2 -and $kind -eq 2)) {
    throw 'Dynamic linking and TLS are unsupported.'
  }
  if ($type -eq 1 -and ($elf[$ph + 24] -band 1)) { $executable = $true }
}
if (!$executable) { throw 'ELF has no executable PT_LOAD segment.' }
if ($kind -eq 3 -or $GsTls) {
  # Check the exact bytes being transmitted. The shared loader validates
  # the load bias, staging overlap and allowed PT_DYNAMIC tags before UART.
  $dir = Join-Path $PSScriptRoot ('../build/obj_pie_' + [guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path $dir | Out-Null
  $copy = Join-Path $dir 'guest.elf'
  try {
    [IO.File]::WriteAllBytes($copy, $elf)
    $profile = @()
    if ($GsTls) { $profile += '--gs-tls' }
    if ($SelfReloc) { $profile += '--self-reloc' }
    $report = & python -B "$PSScriptRoot/check_elf.py" @profile $copy
    if ($LASTEXITCODE) { throw "Unsupported ELF layout: $report" }
  } finally {
    if (Test-Path -LiteralPath $copy) { Remove-Item -LiteralPath $copy }
    Remove-Item -LiteralPath $dir
  }
}
$header = '{0:X8}{1:X8}' -f $elf.Length, (Get-XosCrc32 $elf)

$uart = [IO.Ports.SerialPort]::new($Port,562500,'None',8,'One')
$phase = 'opening the console'
try {
  $uart.ReadTimeout = $TimeoutSeconds * 1000
  $uart.WriteTimeout = 2000
  $uart.Open()
  Start-Sleep -Milliseconds 200
  $uart.DiscardInBuffer()
  $phase = 'checking the idle shell'
  Send-XosCommand ''
  if ((Read-XosReply) -cne '') { throw 'Expected an idle XilianOS shell.' }
  Send-XosCommand 'info'
  Assert-XosLine 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM'
  if ((Read-XosReply) -cne '') { throw 'Unexpected output after kernel banner.' }

  # Older kernels share the banner. Never send a header or payload without ELF1.
  $phase = 'waiting for linux :uart support'
  Send-XosCommand $command
  Assert-XosLine 'XOS ELF1'
  $uart.Write($header)
  for ($offset = 0; $offset -lt $elf.Length; $offset += 512) {
    $phase = "transferring ELF at byte $offset"
    Assert-XosLine 'NEXT'
    $count = [Math]::Min(512, $elf.Length - $offset)
    $uart.Write([BitConverter]::ToString($elf,$offset,$count).Replace('-',''))
  }
  $phase = 'checking the ELF transfer'
  Assert-XosLine 'ELF OK'
  $phase = 'waiting for program exit'
  $reply = Read-XosReply
  if ($reply -cnotmatch '(?:^|\r\n)Exit (0|[1-9][0-9]{0,2})\r\n\z' -or [int]$Matches[1] -gt 255) {
    throw "No valid guest exit status. Kernel replied [$reply]"
  }
  # A nonzero guest result is valid output, distinct from a transfer failure.
  Write-Output $reply.Substring(0, $reply.Length - 2)
} catch {
  throw "Failed while $phase on $Port. $($_.Exception.Message)"
} finally {
  $uart.Dispose()
}
