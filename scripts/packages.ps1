# Build standalone i386 executables. Keep the same bytes on disk and in the catalog.
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$catalog = foreach ($name in 'echo','id','uname','wc') {
  $file = & "$PSScriptRoot/build_app.ps1" -LinuxAbi -Source "$root/apps/tools/$name.c" -Output "$root/build/tool_$name.elf"
  $assembly = & objdump -d -Mintel $file
  if ($LASTEXITCODE -or ($assembly -match '\s(rep(n?z)?|bt|bsf|bsr)\s')) {
    throw "Invalid ELF or unsupported compact instruction in $name"
  }
  $bytes = [IO.File]::ReadAllBytes($file)
  "static const uint8_t tool_$name[] = {"
  for ($i = 0; $i -lt $bytes.Length; $i += 32) {
    ($bytes[$i..([Math]::Min($i + 31,$bytes.Length - 1))] -join ',') + ','
  }
  '};'
}
Set-Content -LiteralPath "$root/build/tools.inc" -Value $catalog -Encoding ascii
