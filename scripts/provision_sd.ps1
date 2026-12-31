# Build only by default. -Install creates XOSBOOT.BIN or, with -HD, XOSHD.BIN.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$Install, [string]$Port, [switch]$HD,
      [switch]$KeepAppSymbols, [ValidatePattern('\A[0-9]{4}\z')][string]$RestoreEnv)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envOptions = @{ KeepAppSymbols = $KeepAppSymbols }
if ($PSBoundParameters.ContainsKey('RestoreEnv')) { $envOptions.RestoreEnv = $RestoreEnv }
if ($Install -and !$Port) { throw 'Provide the ROM serial port' }
& "$PSScriptRoot/build.ps1" -Hardware $Hardware -Pack @envOptions
$name = if ($HD) { 'provision_hd' } else { 'provision' }
$filename = if ($HD) { 'XOSHD.BIN' } else { 'XOSBOOT.BIN' }
$src = @("$root/boot/$name.c","$root/build/fatfs/module.c","$root/build/fatfs/ffunicode.c")
$file = & "$Hardware/scripts/build_tn20_c.ps1" -Source $src
Copy-Item $file "$root/build/$name.bin"
if ($Install) {
  & pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $file -Mode32 -WaitForHalt -TimeoutSeconds 600 | Tee-Object -Variable transcript
  if ($LASTEXITCODE -or $transcript -cnotcontains "$filename VERIFIED") { throw 'Install not verified' }
} else {
  Write-Output "$root/build/$name.bin"
}
