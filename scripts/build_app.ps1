# Build a statically linked XilianOS ELF32 app. No conversion to a flat binary.
param([switch]$LinuxAbi, [switch]$Libc, [switch]$Int80, [string]$Source = "$PSScriptRoot/../apps/hello.c",
      [string]$Output = "$PSScriptRoot/../build/HELLO.ELF", [switch]$Pie, [switch]$Strip, [switch]$SelfReloc)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($SelfReloc -and (!$Pie -or !$PSBoundParameters.ContainsKey('Source'))) {
  throw 'Self relocation requires -LinuxAbi -Pie and a guest source with _start.'
}
if ($Pie) {
  if (!$LinuxAbi -or !$PSBoundParameters.ContainsKey('Output') -or !$Output) {
    throw 'Static PIE requires -LinuxAbi and an explicit -Output file.'
  }
  if (!$PSBoundParameters.ContainsKey('Source')) { $Source = "$root/tests/linux_pie.s" }
}
if ($LinuxAbi -and !$Pie -and !$PSBoundParameters.ContainsKey('Source')) { $Source = "$root/tests/linux_entry.s" }
if ($LinuxAbi -and !$PSBoundParameters.ContainsKey('Output')) { $Output = "$root/build/ABI.ELF" }
if ($Libc -and !$PSBoundParameters.ContainsKey('Source')) { $Source = "$root/apps/libdemo.c" }
if ($Libc -and !$PSBoundParameters.ContainsKey('Output')) { $Output = "$root/build/LIBC.ELF" }
$dir = Join-Path $root ('build/obj_app_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$ld = Get-Command ld.lld -ErrorAction SilentlyContinue
$argsLd = @()
if ($ld) {
  $linker = $ld.Source
} else {
  $sysroot = & rustc --print sysroot
  if ($LASTEXITCODE) { throw 'Install ld.lld or Rust for Windows x64' }
  $linker = Join-Path $sysroot 'lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe'
  $argsLd = @('-flavor','gnu')
}
$flags = @('--target=i386-none-elf','-march=i386','-std=c11','-Oz','-ffreestanding',
           '-msoft-float','-mno-sse','-mno-mmx','-fno-stack-protector',
           '-fno-unwind-tables','-fno-asynchronous-unwind-tables','-Wall','-Wextra')
if ($Pie) { $flags += '-fPIE' } else { $flags += @('-fno-pic','-fno-pie') }
if ($Int80) { $flags += '-DXOS_INT80=1' }
if ($LinuxAbi) {
  if ($Libc -or $Int80) { throw 'Linux entry cannot use the native runtime' }
  $flags[0] = '--target=i386-linux-gnu'
  if ($Source -match '\.s$') { $flags = @('--target=i386-linux-gnu','-march=i386') }
}
$includes = @('-I', "$root/apps")
$extra = @()
if ($Libc) {
  $includes += @('-I', "$root/libc/include")
  $objects = foreach ($unit in 'start','string','heap','files','stdio','format') {
    $obj = "$dir/$unit.o"
    & clang @flags @includes -ffunction-sections -fdata-sections -c "$root/libc/$unit.c" -o $obj
    if ($LASTEXITCODE) { throw "libc compile failed: $unit" }
    $obj
  }
  & ar rcs "$dir/libc.a" @objects
  if ($LASTEXITCODE) { throw 'Cannot create libc.a' }
  $extra = @('-u','xos_main',"$dir/libc.a")
}
& clang @flags @includes -c (Resolve-Path -LiteralPath $Source).Path -o "$dir/app.o"
if ($LASTEXITCODE) { throw 'Application compilation failed' }
$layout = if ($Pie) {
  $start = '_start'
  if ($SelfReloc) {
    & clang --target=i386-linux-gnu -march=i386 -c "$root/apps/pie_start.s" -o "$dir/pie_start.o"
    if ($LASTEXITCODE) { throw 'Static PIE startup assembly failed' }
    $extra += "$dir/pie_start.o"
    $start = '_xos_pie_start'
  }
  @('-pie','--no-dynamic-linker','--fatal-warnings','-e',$start)
} elseif ($LinuxAbi) {
  @('--image-base=0x100000','--fatal-warnings','-e','_start')
} else {
  @('-T',"$root/apps/app.ld")
}
if ($Strip) { $argsLd += '--strip-all' }
# Only native embedded probes use our byte-copy loader. Keep app.ld's
# 4 KiB virtual gap, but avoid a page of padding in each two-segment ELF.
if ($Strip -and !$LinuxAbi) { $argsLd += @('-z','max-page-size=16') }
& $linker @argsLd -m elf_i386 -static --gc-sections @layout -o "$dir/app.elf" "$dir/app.o" @extra
if ($LASTEXITCODE) { throw 'Application link failed' }
if ((Get-Item "$dir/app.elf").Length -gt 3145728) { throw 'ELF exceeds 3 MiB' }
if ($Pie) {
  # -static -pie can still require runtime relocations, e.g. for a pointer
  # initializer. Only publish an image accepted by the kernel loader.
  $policy = @()
  if ($SelfReloc) { $policy += '--self-reloc' }
  $report = & python -B "$PSScriptRoot/check_elf.py" @policy "$dir/app.elf"
  if ($LASTEXITCODE) { throw "Unsupported static PIE: $report" }
}
Copy-Item -LiteralPath "$dir/app.elf" -Destination $Output
Write-Output (Resolve-Path -LiteralPath $Output).Path
