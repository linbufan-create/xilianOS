# Build only by default. -Install creates XOSBOOT.BIN through the temporary guest.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$Install, [string]$Port)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($Install -and !$Port) { throw 'Provide the ROM serial port' }
& "$PSScriptRoot/build.ps1" -Hardware $Hardware -Pack
$src = @("$root/boot/provision.c","$root/build/fatfs/module.c","$root/build/fatfs/ffunicode.c")
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source $src
Copy-Item $file "$root/build/provision.bin"
if ($Install) {
  & pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $file -Mode32 -WaitForHalt -TimeoutSeconds 600 | Tee-Object -Variable transcript
  if ($LASTEXITCODE -or $transcript -cnotcontains 'XOSBOOT.BIN VERIFIED') { throw 'Install not verified' }
} else {
  Write-Output "$root/build/provision.bin"
}
