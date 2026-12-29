# Board must be at XL32 READY. Use a sparse synthetic disk instead of the SD card.
[CmdletBinding(DefaultParameterSetName='Hardware')]
param([Parameter(Mandatory,ParameterSetName='Hardware')][string]$Port,
      [Parameter(Mandatory,ParameterSetName='Offline')][switch]$BuildOnly, [switch]$Int80, [switch]$Idt, [switch]$LinuxProbe,
      [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ($Idt) { $Int80 = $true }
& "$root/scripts/fatfs.ps1"
& "$root/scripts/handoff.ps1"
& "$root/scripts/packages.ps1"
& "$root/scripts/demo.ps1"
& "$root/scripts/demo.ps1" -StatusTest
& "$root/scripts/demo.ps1" -SysTest
& "$root/scripts/demo.ps1" -LibDemo
& "$root/scripts/demo.ps1" -Int80
& "$root/scripts/demo.ps1" -Idt
& "$root/scripts/demo.ps1" -LinuxAbi
& "$root/scripts/demo.ps1" -LinuxFiles
& "$root/scripts/demo.ps1" -LinuxCwd
& "$root/scripts/demo.ps1" -LinuxMemory
& "$root/scripts/demo.ps1" -LinuxFb
& "$root/scripts/demo.ps1" -FbDemo
& "$root/scripts/demo.ps1" -LibTest -Int80:$Int80
$sources = @("$root/kernel/main.c", "$root/kernel/wifi.c", "$root/kernel/app.c", "$root/kernel/pkg.c", "$root/kernel/elf_uart.c", "$root/kernel/idt.c", "$root/kernel/syscall.c", "$root/kernel/elf32.c",
             "$root/kernel/linux_stack.c", "$root/kernel/linux_fs.c", "$root/kernel/linux_memory.c",
             "$root/kernel/linux_poll.c", "$root/kernel/linux_filemap.c",
             "$root/kernel/compact_tls.c",
             "$root/kernel/devfs.c", "$root/kernel/video.c", "$root/kernel/console.c", "$root/kernel/screen.c",
             "$root/kernel/ui/model.c", "$root/kernel/ui/tui.c", "$root/kernel/ui/gui.c", "$root/kernel/ui/wide.c", "$root/kernel/ui/pixels.c", "$root/tests/fixture_sky.c",
             "$root/kernel/path.c", "$root/kernel/vfs.c", "$root/kernel/ramfs.c", "$root/kernel/fs_shell.c", "$root/tests/fixture.c",
             "$root/build/fatfs/module.c", "$root/build/fatfs/ffunicode.c")
function Build-XosFixture([string[]]$Files) {
  $binary = & "$Hardware/scripts/build_tn20_c.ps1" -Source $Files
  $map = Join-Path (Split-Path $binary) 'guest.map'
  $end = Select-String -LiteralPath $map -Pattern '^\s*([a-fA-F0-9]+)\s+.*__bss_end = '
  if (!$end -or [Convert]::ToUInt32($end.Matches[0].Groups[1].Value,16) -gt 0x40000) {
    throw "Fixture kernel would overlap ELF staging. Check $map"
  }
  return $binary
}
$image = Build-XosFixture $sources
if ($BuildOnly) {
  Copy-Item -LiteralPath $image -Destination "$root/build/fixture.bin"
  Write-Output "$root/build/fixture.bin"
  return
}
& pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $image -Mode32
if ($LASTEXITCODE) { throw 'Upload failed' }
$commands = 'sd','ls','cat message.txt','cat empty.txt','cat broken.txt','cat absent',
            'run empty.txt','run message.txt','run broken.txt','run absent',
            'run /HELLO.ELF FAT32','run STATUS.ELF 7','run /syscheck.elf message.txt verify','run :sys empty.txt',
            'run libtest.elf','libc input','cat /ram/persist','rm /ram/persist',
            'cp /sd/HELLO.ELF /ram/demo','cp /sd/HELLO.ELF /ram/demo','run /ram/demo RAMFS',
            'cp /sd/broken.txt /ram/bad','cat /ram/bad','ls /ram','run :libc /','run :libc message.txt',
            'run :sys broken.txt','run :sys absent','run :sys -','Serial input test','run "hello.elf" "two words"','halt'
if ($Int80) {
  $commands = @('cd /ram','linux :cwd /ram','pwd','cd -','xpm -S wc','wc -c MESSAGE.TXT',
                'xpm -R wc','rmdir /ram/bin','run :int80','run :int80 message.txt verify',
                'run :int80 -','int80 stdin') + $commands
}
if ($Idt) { $commands = @('run :idt') + $commands }
$result = ($commands | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach) -join "`n"
if ($LASTEXITCODE) { throw 'Console failed' }
$result = $result.Replace("`r","")
if ($Idt -and !$result.Contains("IDT OK: INT3 INTO 80 81 FF`nExit 0")) {
  throw "IDT failure: $result"
}
if ($Int80) {
  foreach ($marker in "linux :cwd /ram`ni386 cwd OK`nExit 0`npwd`n/ram`ncd -`n/sd",
                      "xpm -S wc`nInstalled /ram/bin/wc`nwc -c MESSAGE.TXT`n524 MESSAGE.TXT`nExit 0",
                      "xpm -R wc`nRemoved`nrmdir /ram/bin`nOK", "INT 80h OK`nstderr`nbrk OK`nExit 42","INT 80h OK`nfile OK`nExit 0","int80 stdin`nExit 0") {
    if (!$result.Contains($marker)) { throw "INT 80h failure: $result" }
  }
}
foreach ($expected in 'MBR p2 FAT32 LBA=2048 sectors=70000', '524 MESSAGE.TXT',
         (('A' * 511) + "`nxos> ?hello"), "cat empty.txt`n`ncat broken.txt",
         'Filesystem read failed','Not found','Invalid ELF size','Expected a little-endian i386 ELF32 executable',
         'VFS RAMFS PASS',"cat /ram/persist`nacross launches`nrm /ram/persist`nOK",
         "cp /sd/HELLO.ELF /ram/demo`nAlready exists","Hello from ELF32 RAMFS`nExit 0",
         "cp /sd/broken.txt /ram/bad`nFilesystem read failed`ncat /ram/bad`nNot found",
         "stdin libc input`nLIBC PASS`nExit 0","- LIBTEST.ELF`nExit 0","size=524 read=64 position=64`nend=524`nExit 0",
         'ELF read failed',"Serial input test`nExit 0","status test`nExit -7","Hello from ELF32 FAT32`nExit 0","Hello from ELF32 two words`nExit 0",'XL32 DONE') {
  if (!$result.Contains($expected)) { throw "Unexpected transcript: $result" }
}
if (([regex]::Matches($result,"file OK`nExit 0").Count -ne (2 + [int]$Int80.IsPresent)) -or !$result.Contains("Exit -5") -or !$result.Contains("Exit -2")) {
  throw "File syscall failure: $result"
}
if ($result -match '(?m)^\d+ bad$') { throw 'Failed copy leaked a file' }
Write-Output 'XILIANOS VFS RAMFS PASS'
Write-Output 'XILIANOS FAT32 FIXTURE PASS'
if ($LinuxProbe) {
  # Optional second boot. Reuse the HELLO.ELF clusters on the synthetic disk.
  Push-Location $root
  try {
    # Use a fresh tmpfs directory so i386 stat can represent the inode.
    $dir = & wsl -d Ubuntu --exec mktemp -d /dev/shm/xos-fs.XXXXXXXX
    if ($LASTEXITCODE -or $dir -cnotmatch '^/dev/shm/xos-fs\.[a-zA-Z0-9]{8}$') {
      throw 'Cannot create private tmpfs directory'
    }
    $files = & wsl -d Ubuntu --exec ./build/FILES.ELF $dir
    if ($LASTEXITCODE -or $files -cne 'i386 files OK') {
      throw "Linux file reference failed at line $LASTEXITCODE in $dir"
    }
    $memory = & wsl -d Ubuntu --exec ./build/MEMORY.ELF $dir
    if ($LASTEXITCODE -or $memory -cne 'i386 memory OK') {
      throw "Linux memory reference failed at line $LASTEXITCODE in $dir"
    }
    Write-Output "Linux memory: $memory, SHA256 $((Get-FileHash build/MEMORY.ELF).Hash)"
    & wsl -d Ubuntu --exec rmdir $dir
    if ($LASTEXITCODE) { throw "Temporary directory not empty: $dir" }
    Write-Output "Linux files: $files, SHA256 $((Get-FileHash build/FILES.ELF).Hash)"
    $entry = & wsl -d Ubuntu --exec env -i LANG=C HOME=/ PATH=/ram:/sd ./build/ABI.ELF alpha 'two words'
    if ($LASTEXITCODE -ne 37 -or $entry -cne 'i386 stack envp auxv regs errno OK') {
      throw "Linux startup reference failed: $entry"
    }
    Write-Output "Linux entry: $entry, exit 37, SHA256 $((Get-FileHash build/ABI.ELF).Hash)"
    $bad = & wsl -d Ubuntu --exec env -i LANG=C ./build/ABI.ELF wrong
    if ($LASTEXITCODE -ne 11 -or $bad) { throw 'Linux argument negative control failed' }
    & wsl -d Ubuntu --exec as --32 tests/linux_i386.s -o build/i386.o
    if ($LASTEXITCODE) { throw 'Linux assembly failed' }
    & wsl -d Ubuntu --exec ld -m elf_i386 -static -Ttext-segment=0x100000 -o build/I386.ELF build/i386.o
    if ($LASTEXITCODE) { throw 'Linux link failed' }
    $linux = & wsl -d Ubuntu --exec ./build/I386.ELF
    if ($LASTEXITCODE -ne 37 -or $linux -cne 'i386 write OK') { throw 'Linux i386 reference failed' }
    $bytes = [IO.File]::ReadAllBytes("$root/build/I386.ELF")
    Write-Output "Linux i386: $linux, exit 37, SHA256 $((Get-FileHash build/I386.ELF).Hash)"
    Set-Content build/i386.inc ($bytes -join ',') -Encoding ascii
    Set-Content build/fixture_linux.c @('#define XOS_LINUX_PROBE', '#include "../tests/fixture.c"') -Encoding ascii
    $probeSources = $sources -replace '/tests/fixture.c$', '/build/fixture_linux.c'
    $probeSources = $probeSources -replace '/kernel/syscall.c$', '/tests/trace_syscall.c'
    $image = Build-XosFixture $probeSources
    & pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $image -Mode32
    if ($LASTEXITCODE) { throw 'Probe upload failed' }
    $checks = 'linux :memory /ram','linux :memory /ram input','abc','linux :files /ram','linux :files /sd fixture','linux :abi alpha "two words"','linux :abi wrong','linux /HELLO.ELF','run /HELLO.ELF','halt'
    $log = ($checks | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach) -join "`n"
    Write-Output $log
    $log = $log.Replace("`r","")
    if ($LASTEXITCODE -or !$log.Contains("ABI six arguments OK`ni386 stack envp auxv regs errno OK`nExit 37`n") -or
        !$log.Contains("linux :abi wrong`nExit 11`n") -or
        !$log.Contains("linux /HELLO.ELF`ni386 write OK`nExit 37`n") -or
        !$log.Contains("run /HELLO.ELF`ni386 write OK`nExit 37`n")) {
      throw 'XilianOS i386 probe failed'
    }
    if (!$log.Contains("linux :files /ram`ni386 files OK`nExit 0`n") -or
        !$log.Contains("linux :files /sd fixture`ni386 FAT32 OK`nExit 0`n")) {
      throw 'i386 file ABI failure (exit code is the source line)'
    }
    if (!$log.Contains("linux :memory /ram`ni386 memory OK`nExit 0`n") -or
        !$log.Contains("linux :memory /ram input`ni386 memory OK`nExit 0`n")) {
      throw 'i386 memory ABI failure (exit code is the source line)'
    }
    Write-Output 'XILIANOS I386 MEMORY PASS'
    Write-Output 'XILIANOS I386 FILES PASS'
    Write-Output 'XILIANOS I386 ENTRY PASS'
    Write-Output 'XILIANOS I386 WRITE EXIT PASS'
  } finally {
    Pop-Location
  }
}
