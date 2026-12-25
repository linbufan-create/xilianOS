# Board must be at XL32 READY. Use a sparse synthetic disk instead of the SD card.
param([Parameter(Mandatory)][string]$Port,
      [string]$Hardware = 'C:\Tools\x86_cpu_from_scratch')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$root/scripts/fatfs.ps1"
& "$root/scripts/demo.ps1"
& "$root/scripts/demo.ps1" -StatusTest
$sources = @("$root/kernel/main.c", "$root/kernel/app.c", "$root/kernel/elf32.c", "$root/tests/fixture.c",
             "$root/build/fatfs/module.c", "$root/build/fatfs/ffunicode.c")
$image = & "$Hardware/scripts/build_tn20_c.ps1" -Source $sources
& pwsh -NoProfile -File "$Hardware/scripts/send_tn20.ps1" -Port $Port -File $image -Mode32
if ($LASTEXITCODE) { throw 'Upload failed' }
$commands = 'sd','ls','cat message.txt','cat empty.txt','cat broken.txt','cat absent',
            'run empty.txt','run message.txt','run broken.txt','run absent',
            'run /HELLO.ELF FAT32','run STATUS.ELF 7','run "hello.elf" "two words"','halt'
$result = ($commands | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach) -join "`n"
if ($LASTEXITCODE) { throw 'Console failed' }
$result = $result.Replace("`r","")
foreach ($expected in 'MBR p2 FAT32 LBA=2048 sectors=70000', '524 MESSAGE.TXT',
         (('A' * 511) + "`nxos> ?hello"), "cat empty.txt`n`ncat broken.txt",
         'Filesystem read failed','Not found','Invalid ELF size','Expected a little-endian i386 ELF32 executable',
         'ELF read failed',"status test
Exit -7","Hello from ELF32 FAT32`nExit 0","Hello from ELF32 two words`nExit 0",'XL32 DONE') {
  if (!$result.Contains($expected)) { throw "Unexpected transcript: $result" }
}
Write-Output 'XILIANOS FAT32 FIXTURE PASS'
