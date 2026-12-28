# Preserve the demo as an ELF, including both program headers.
param([switch]$StatusTest, [switch]$SysTest, [switch]$LibDemo, [switch]$LibTest, [switch]$Int80, [switch]$Idt, [switch]$LinuxAbi, [switch]$LinuxFiles, [switch]$LinuxCwd, [switch]$LinuxMemory, [switch]$LinuxFb, [switch]$FbDemo, [switch]$Strip)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($LinuxFb) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -LinuxAbi -Source "$root/tests/linux_fb.c" -Output "$root/build/FBTEST.ELF"
  $name = 'linux_fb'
} elseif ($FbDemo) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Libc -Source "$root/apps/fbdemo.c" -Output "$root/build/FBDEMO.ELF"
  $name = 'fbdemo'
} elseif ($LinuxMemory) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -LinuxAbi -Source "$root/tests/linux_memory.c" -Output "$root/build/MEMORY.ELF"
  $name = 'linux_memory'
} elseif ($LinuxFiles) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -LinuxAbi -Source "$root/tests/linux_files.c" -Output "$root/build/FILES.ELF"
  $name = 'linux_files'
} elseif ($LinuxCwd) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -LinuxAbi -Source "$root/tests/linux_cwd.c" -Output "$root/build/CWD.ELF"
  $name = 'linux_cwd'
} elseif ($LinuxAbi) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -LinuxAbi -Source "$root/tests/linux_entry.s" -Output "$root/build/ABI.ELF"
  $name = 'abi'
} elseif ($LibDemo) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Libc -Source "$root/apps/libdemo.c" -Output "$root/build/LIBC.ELF"
  $name = 'libdemo'
} elseif ($LibTest) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Int80:$Int80 -Libc -Source "$root/tests/libc_check.c" -Output "$root/build/LIBTEST.ELF"
  $name = 'libtest'
} elseif ($Idt) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Int80 -Source "$root/apps/idtcheck.c" -Output "$root/build/IDT.ELF"
  $name = 'idtcheck'
} elseif ($Int80) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Int80 -Source "$root/apps/syscheck.c" -Output "$root/build/INT80.ELF"
  $name = 'intcheck'
} elseif ($SysTest) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Source "$root/apps/syscheck.c" -Output "$root/build/SYSCHECK.ELF"
  $name = 'syscheck'
} elseif ($StatusTest) {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip -Source "$root/tests/status.c" -Output "$root/build/STATUS.ELF"
  $name = 'status'
} else {
  $elf = & "$PSScriptRoot/build_app.ps1" -Strip:$Strip
  $name = 'demo'
}
$bytes = [IO.File]::ReadAllBytes($elf)
$lines = for ($i = 0; $i -lt $bytes.Length; $i += 32) {
  ($bytes[$i..([Math]::Min($i + 31,$bytes.Length - 1))] -join ',') + ','
}
Set-Content "$root/build/$name.inc" $lines -Encoding ascii
