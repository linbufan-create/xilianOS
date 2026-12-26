# Board must be at XL32 READY. Use a sparse synthetic disk instead of the SD card.
param([Parameter(Mandatory)][string]$Port, [switch]$Int80,
      [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$root/scripts/fatfs.ps1"
& "$root/scripts/demo.ps1"
& "$root/scripts/demo.ps1" -StatusTest
& "$root/scripts/demo.ps1" -SysTest
& "$root/scripts/demo.ps1" -LibDemo
& "$root/scripts/demo.ps1" -Int80
& "$root/scripts/demo.ps1" -LibTest -Int80:$Int80
$sources = @("$root/kernel/main.c", "$root/kernel/app.c", "$root/kernel/syscall.c", "$root/kernel/elf32.c",
             "$root/kernel/vfs.c", "$root/kernel/ramfs.c", "$root/kernel/fs_shell.c", "$root/tests/fixture.c",
             "$root/build/fatfs/module.c", "$root/build/fatfs/ffunicode.c")
$image = & "$Hardware/scripts/build_tn20_c.ps1" -Source $sources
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
  $commands = @('run :int80','run :int80 message.txt verify','run :int80 -','int80 stdin') + $commands
}
$result = ($commands | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach) -join "`n"
if ($LASTEXITCODE) { throw 'Console failed' }
$result = $result.Replace("`r","")
if ($Int80) {
  foreach ($marker in "INT 80h OK`nstderr`nbrk OK`nExit 42","INT 80h OK`nfile OK`nExit 0","int80 stdin`nExit 0") {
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
