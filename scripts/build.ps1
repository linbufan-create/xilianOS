param([switch]$Pack, [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch', [switch]$ShellOnly, [switch]$FitProm,
      [switch]$KeepAppSymbols, [ValidatePattern('\A[0-9]{4}\z')][string]$RestoreEnv)
$ErrorActionPreference = 'Stop'
if ($FitProm -and !$ShellOnly) { throw 'Use -FitProm only with -ShellOnly' }
if ($ShellOnly -and $KeepAppSymbols) { throw '-KeepAppSymbols needs the full Tang kernel' }
if ($ShellOnly -and $RestoreEnv) { throw '-RestoreEnv needs the full Tang kernel' }
$root = Split-Path -Parent $PSScriptRoot
& "$PSScriptRoot/fatfs.ps1"
& "$root/scripts/handoff.ps1"
# Keep ABI.ELF byte-identical for the live reference check. The optional
# development build retains symbol tables in all the embedded ELF probes.
foreach ($kind in 'Demo','SysTest','Int80','Idt','LinuxAbi','LinuxFiles','LinuxCwd',
                  'LinuxMemory','LinuxFb','FbDemo','LibDemo') {
  $options = @{ Strip = (!$KeepAppSymbols -and ($FitProm -or !$ShellOnly) -and $kind -ne 'LinuxAbi') }
  if ($kind -ne 'Demo') { $options[$kind] = $true }
  & "$root/scripts/demo.ps1" @options
}
$elfLoader = if ($FitProm) { "$root/kernel/elf32_prom.c" } else { "$root/kernel/elf32.c" }
$dispatcher = if ($FitProm) { "$root/kernel/syscall_prom.c" } else { "$root/kernel/syscall.c" }
$app = if ($FitProm) { "$root/kernel/app_prom.c" } else { "$root/kernel/app.c" }
$ramFs = if ($FitProm) { "$root/kernel/ramfs_prom.c" } else { "$root/kernel/ramfs.c" }
$memory = if ($FitProm) { "$root/kernel/linux_memory_prom.c" } else { "$root/kernel/linux_memory.c" }
$linuxFs = if ($FitProm) { "$root/kernel/linux_fs_prom.c" } else { "$root/kernel/linux_fs.c" }
$fs = "$root/kernel/fs.c"
$main = if ($FitProm) { "$root/kernel/main_prom.c" } else { "$root/kernel/main.c" }
if (!$ShellOnly) {
  # Opt in to a single trusted read-only boot snapshot. Default to manual loading.
  $main = "$root/build/main_env.c"
  @("#define XOS_ENV `"$RestoreEnv`"", '#include "../kernel/main.c"') |
    Set-Content -LiteralPath $main -Encoding ascii
  $ramFs = "$root/kernel/ramfs_env.c"
  $fs = "$root/kernel/fs_env.c"
}
$sources = @($main, $app, "$root/kernel/idt.c", $dispatcher, $elfLoader,
             "$root/kernel/linux_stack.c", $linuxFs, $memory,
             "$root/kernel/compact_tls.c",
             "$root/kernel/devfs.c", "$root/kernel/video.c", "$root/kernel/console.c", "$root/kernel/screen.c",
             "$root/kernel/path.c", "$root/kernel/vfs.c", $ramFs, "$root/kernel/fs_shell.c", $fs,
             "$root/build/fatfs/module.c", "$root/build/fatfs/ffunicode.c")
if (!$FitProm) { $sources += @("$root/kernel/wifi.c", "$root/kernel/linux_poll.c", "$root/kernel/linux_filemap.c") }
if ($ShellOnly) {
  $sources += @("$root/kernel/ui/none.c", "$root/kernel/pkg_none.c")
} else {
  & "$root/scripts/packages.ps1"
  $sources += @("$root/kernel/xenv.c", "$root/kernel/pkg.c", "$root/kernel/elf_uart.c")
  $sources += @("$root/kernel/ui/model.c", "$root/kernel/ui/tui.c", "$root/kernel/ui/gui.c", "$root/kernel/ui/wide.c", "$root/kernel/ui/pixels.c", "$root/kernel/ui/sky.c")
}
$sdkOptions = @{}
if ($FitProm -or !$ShellOnly) { $sdkOptions.SplitSections = $true }
$image = & "$Hardware/scripts/build_tn20_c.ps1" -Source $sources @sdkOptions
if (!$image -or !(Test-Path -LiteralPath $image)) { throw 'No kernel image' }
# Even a UART-only kernel must leave the low ELF staging area intact.
$map = Join-Path (Split-Path $image) 'guest.map'
$end = Select-String -LiteralPath $map -Pattern '^\s*([0-9a-fA-F]+)\s+.*__bss_end = '
if (!$end -or [Convert]::ToUInt32($end.Matches[0].Groups[1].Value,16) -gt 0x40000) {
  throw "Kernel BSS overlaps ELF staging or is missing from $map"
}
# A Clang struct copy can introduce REP MOVS on the compact target.
$listing = Join-Path (Split-Path $image) 'guest.lst'
$unsupported = Select-String -LiteralPath $listing -Pattern '\s(rep(n?z)?|bt|bsf|bsr)\s'
if ($unsupported) { throw "Unsupported compact instruction in $listing at $($unsupported[0].Line)" }
New-Item -ItemType Directory -Force "$root/build" | Out-Null
Copy-Item -LiteralPath $image -Destination "$root/build/XilianOS.bin"
if ($Pack) {
  & python "$root/scripts/pack_kernel.py" $map
  if ($LASTEXITCODE) { throw 'SD kernel packing failed' }
}
Write-Output "$root/build/XilianOS.bin"
