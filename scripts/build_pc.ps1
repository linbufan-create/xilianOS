# SPDX-License-Identifier: GPL-3.0-only
# Build the serial i386 Multiboot kernel, without touching the board outputs.
param([string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$sdk = Join-Path $Hardware 'fpga/tn20_c'
$pc = Join-Path $root 'boot/pc'
$work = Join-Path $root ('build/obj_pc_' + [guid]::NewGuid().ToString('N'))
$out = Join-Path $root 'build/pc'
$null = New-Item -ItemType Directory -Path "$work/build","$work/scripts","$work/tests","$work/third_party"

# The app and package catalogs include ../build/*.inc. Run the same generators
# against a private tree so parallel TN20 and PC builds cannot mix outputs.
foreach ($dir in 'kernel','apps','libc') {
  Copy-Item -LiteralPath "$root/$dir" -Destination $work -Recurse
}
Copy-Item -LiteralPath "$root/third_party/xv6" -Destination "$work/third_party" -Recurse
foreach ($file in 'demo','build_app','packages') {
  Copy-Item -LiteralPath "$PSScriptRoot/$file.ps1" -Destination "$work/scripts"
}
foreach ($file in 'check_elf.py','check_elf.c') {
  Copy-Item -LiteralPath "$PSScriptRoot/$file" -Destination "$work/scripts"
}
foreach ($file in 'linux_entry.s','linux_files.c','linux_cwd.c','linux_memory.c','linux_fb.c','linux_tls.c','linux_pie.s','linux_devices.c') {
  Copy-Item -LiteralPath "$root/tests/$file" -Destination "$work/tests"
}
& "$work/scripts/demo.ps1"
foreach ($name in 'SysTest','Int80','Idt','LinuxAbi','LinuxFiles','LinuxCwd','LinuxMemory','LinuxFb','FbDemo','LibDemo') {
  $option = @{$name = $true}
  & "$work/scripts/demo.ps1" @option
}
& "$work/scripts/packages.ps1"
& "$work/scripts/build_app.ps1" -LinuxAbi -Source "$work/tests/linux_tls.c" -Output "$work/TLS.ELF" | Out-Null

& "$work/scripts/build_app.ps1" -LinuxAbi -Pie -Source "$work/tests/linux_pie.s" -Output "$work/PIE.ELF" | Out-Null

& "$work/scripts/build_app.ps1" -LinuxAbi -Source "$work/tests/linux_devices.c" -Output "$work/DEVICES.ELF" | Out-Null

# NASM records its source argument in the ELF symbol table. Keep the
# checkout path off the CD and the file symbol stable across builds.
Push-Location -LiteralPath $pc
try {
  & nasm -f elf32 start.asm -o "$work/start.o"
  if ($LASTEXITCODE) { throw 'PC startup assembly failed' }
} finally {
  Pop-Location
}
$objects = @("$work/start.o")
$flags = @('--target=i386-none-elf','-march=i386','-std=c11','-Oz','-ffreestanding',
           '-msoft-float','-mno-sse','-mno-mmx','-fno-pic','-fno-pie','-fno-stack-protector',
           '-ffunction-sections','-fdata-sections','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
           '-Wall','-Wextra','-Werror','-DXOS_PC=1','-I',"$work/kernel",'-I',$sdk)
$sources = foreach ($name in 'main','app','idt','syscall','elf32','linux_stack','linux_fs','linux_poll','linux_filemap',
                 'linux_memory','devfs','video','console','screen','path','vfs','ramfs','fs_shell',
                 'pkg','elf_uart','ui/none') {
  "$work/kernel/$name.c"
}
foreach ($file in $sources + @("$pc/platform.c","$pc/tls.c","$pc/rtc.c","$sdk/memory.c")) {
  $obj = "$work/unit$($objects.Count).o"
  & clang @flags -c $file -o $obj
  if ($LASTEXITCODE) { throw "PC compilation failed for $file" }
  $objects += $obj
}
$linker = Get-Command ld.lld -ErrorAction SilentlyContinue
$linkFlags = @()
if ($linker) {
  $ld = $linker.Source
} else {
  $sysroot = & rustc --print sysroot
  if ($LASTEXITCODE) { throw 'Install ld.lld or Rust for Windows x64' }
  $ld = Join-Path $sysroot 'lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe'
  $linkFlags = @('-flavor','gnu')
}
& $ld @linkFlags -m elf_i386 --gc-sections -z max-page-size=4096 -T "$pc/pc.ld" "-Map=$work/pc.map" -o "$work/XilianOS.elf" @objects
if ($LASTEXITCODE) { throw 'PC link failed' }
$null = New-Item -ItemType Directory -Path $out -Force
Copy-Item -LiteralPath "$work/PIE.ELF" -Destination "$out/PIE.ELF"
Copy-Item -LiteralPath "$work/DEVICES.ELF" -Destination "$out/DEVICES.ELF"
Copy-Item -LiteralPath "$work/TLS.ELF" -Destination "$out/TLS.ELF"
Copy-Item -LiteralPath "$work/XilianOS.elf" -Destination "$out/XilianOS.elf"
Write-Output (Resolve-Path -LiteralPath "$out/XilianOS.elf").Path
