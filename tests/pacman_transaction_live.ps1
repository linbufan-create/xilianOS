#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Use a fresh isolated -r root on an idle, already staged XilianOS session.
# No reboot, persistent storage operation, cwd change or resident replacement.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port, [switch]$Gzip,
      [switch]$Tools, [switch]$Dependencies, [switch]$Upgrade, [switch]$Sync, [switch]$SelfCheck,
      [switch]$ByName, [switch]$Multi, [switch]$GroupRemove, [switch]$AsDeps, [switch]$SysUpgrade,
      [switch]$Database, [switch]$LegacyRename, [switch]$Recursive, [switch]$AutoDeps)
if ($AutoDeps -and ($SysUpgrade -or $Upgrade -or $AsDeps)) {
  throw 'Use -AutoDeps on its own or with -ByName.'
}
if ($AutoDeps) { $Upgrade = $true }
if ($Recursive -and !$GroupRemove) { throw 'Use -Recursive with -Sync -Multi -GroupRemove.' }
if ($LegacyRename -and !$Database) { throw 'Use -LegacyRename with -Database.' }
if ($Database -and ($Tools -or $Dependencies -or $Upgrade -or $Sync -or $SelfCheck)) {
  throw 'Use -Database only with the machine fixture.'
}
if ($SysUpgrade -and (!$ByName -or $AsDeps)) {
  throw 'Use -SysUpgrade with -Upgrade -ByName and without -AsDeps.'
}
if ($AsDeps -and !$ByName) { throw 'Use -AsDeps with -Upgrade -ByName.' }
if ($GroupRemove -and !$Multi) { throw 'Use -GroupRemove with -Sync -Multi.' }
if ($Multi -and !$Sync) { throw 'Use -Multi with -Sync.' }
if ($ByName -and !$Upgrade) { throw 'Use -ByName with -Upgrade.' }
if ($SelfCheck -and ($Sync -or $Dependencies -or $Tools -or $Gzip -or $Upgrade)) {
  throw 'Use -SelfCheck on its own.'
}
if ($Sync -and ($Dependencies -or $Tools -or $Gzip -or $Upgrade)) { throw 'Use -Sync on its own.' }
if ($Upgrade -and ($Dependencies -or $Tools -or $Gzip)) { throw 'Use -Upgrade on its own.' }
if ($Dependencies -and ($Tools -or $Gzip)) { throw 'Use -Dependencies on its own.' }
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$boot = "$root/scripts/boot.ps1"
$pm = "$root/build/pacman.elf"
$stem = if ($Tools) { 'pm_tools' } else { 'pm_deliver' }
$package = if ($Tools) { 'xostools' } else { 'machine' }
$members = if ($Tools) { @('echo', 'id', 'uname', 'wc') } else { 'machine' }
$verifier = "$root/build/$stem.elf"
$carrier = if ($Gzip) { "$root/build/${stem}_gzip.elf" } else { $verifier }
$token = [guid]::NewGuid().ToString('N').Substring(0,8)
$base = "/ram/t$token"
$homeView = 'UI GUI Home Files [HD]'

function Invoke-XosShell([string[]]$Commands) {
  $lines = @($Commands | & pwsh -NoProfile -File $boot -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -lt 4 -or
      $lines[0] -cne 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM' -or
      $lines[1] -cne 'Type help for commands. Ctrl+C detaches.') {
    throw 'Expected an idle XilianOS shell.'
  }
  return $lines[2..($lines.Count-1)]
}

function Test-XosShell([string]$Command, [string[]]$Expected) {
  $reply = @(Invoke-XosShell @($Command))
  Write-Output $reply
  if (($reply -join "`n") -cne ((@($Command) + $Expected) -join "`n")) {
    throw "Unexpected shell output for $Command"
  }
}

# Compare the guest's size to the actual ELF member, independent of .PKGINFO.
function Get-XosMotdSize {
  $readSize = "import sys, tarfile; print(tarfile.open(sys.argv[1]).getmember('bin/motd').size)"
  $appSize = & python -B -c $readSize "$root/build/motd-1.0-1-i386.pkg.tar.gz"
  if ($LASTEXITCODE -or $appSize -notmatch '^[1-9][0-9]*$') { throw 'Cannot size motd fixture.' }
  return $appSize
}

function Test-XosGuest([string]$File, [string]$Words, [string]$Expected) {
  if ((Get-FileHash -LiteralPath $File).Hash -cne $hashes[$File]) {
    throw "Guest changed: $File"
  }
  Write-Output "$([IO.Path]::GetFileName($File)) $Words"
  $reply = & "$root/scripts/run_elf.ps1" -Port $Port -File $File -Arguments $Words
  Write-Output $reply
  if ($reply -cne $Expected) { throw "Guest reply differs from [$Expected]" }
}

# Two fresh fixtures leave both input packages intact until cleanup. All
# package operations use the first root. The second holds only the app tar.
function Test-XosDependencies {
  $other = [guid]::NewGuid().ToString('N').Substring(0,8)
  $second = "/ram/t$other"
  $need = "error: motd requires motd-data>=1.9`r`n" +
          "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1"
  $install = "-U --noconfirm -r $base"
  $remove = "-R --noconfirm -r $base"
  $firstReady = $secondReady = $dataInstalled = $appInstalled = $false
  try {
    Test-XosGuest $provider "init $token" "Archive ready`r`nExit 0"
    $firstReady = $true
    Test-XosGuest $consumer "init $other" "Archive ready`r`nExit 0"
    $secondReady = $true
    Test-XosGuest $pm "-T -r $base motd-data>=1.9" "motd-data>=1.9`r`nExit 127"
    Test-XosGuest $pm "$install $second/a" $need
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm "$install $base/a" "installed motd-data 1.10-1`r`nExit 0"
    $dataInstalled = $true
    Test-XosGuest $pm "-T -r $base motd-data>=1.9" "Exit 0"
    Test-XosGuest $pm "-T -r $base motd-data>=1.11" "motd-data>=1.11`r`nExit 127"
    Test-XosGuest $pm "$install $second/a" "installed motd 1.0-1`r`nExit 0"
    $appInstalled = $true
    Test-XosGuest $pm "-Q -r $base" "motd 1.0-1`r`nmotd-data 1.10-1`r`nExit 0"
    Test-XosGuest $pm "-T -r $base motd motd-data=1.10" "Exit 0"
    Test-XosGuest $pm "$remove motd-data" $need
    Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
    Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
    Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
    $appInstalled = $false
    Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
    $dataInstalled = $false
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosShell "ls $base/db/local" @('(empty)')
  } finally {
    if ($appInstalled) {
      Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
    }
    if ($dataInstalled) {
      Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
    }
    if ($secondReady) { Test-XosGuest $consumer "clean $other" "Fixture removed`r`nExit 0" }
    if ($firstReady) { Test-XosGuest $provider "clean $token" "Fixture removed`r`nExit 0" }
  }
  Test-XosShell "ls $second" @('Not found')
  Test-XosShell "ls $base" @('Not found')
}

# The two archive carriers provide input bytes only. The Linux i386 pacman
# ELF discovers the package names and computes the complete installation.
function Test-XosSync {
  $other = [guid]::NewGuid().ToString('N').Substring(0,8)
  $second = "/ram/t$other"
  $repo = "$base/repo"
  $appSize = Get-XosMotdSize
  $add = "-S --noconfirm -r $base motd"
  $remove = "-R --noconfirm -r $base"
  $one = $two = $folder = $appCopy = $dataCopy = $installed = $false
  try {
    Test-XosGuest $provider "init $token" "Archive ready`r`nExit 0"
    $one = $true
    Test-XosGuest $consumer "init $other" "Archive ready`r`nExit 0"
    $two = $true
    Test-XosShell "mkdir $repo" @('OK')
    $folder = $true
    Test-XosShell "cp $second/a $repo/app.pkg.tar.gz" @('OK')
    $appCopy = $true
    Test-XosGuest $pm "-Sl -r $base" "offline motd 1.0-1`r`nExit 0"
    Test-XosGuest $pm $add "error: motd requires motd-data>=1.9`r`nExit 1"
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosShell "cp $base/a $repo/data.pkg.tar" @('OK')
    $dataCopy = $true
    Test-XosGuest $pm "-Slq -r $base" "motd`r`nmotd-data`r`nExit 0"
    Test-XosGuest $pm "-Ssq -r $base MOTD WelCome" "motd-data`r`nExit 0"
    Test-XosGuest $pm "-Ss -r $base print text" "Exit 1"
    $details = "Repository     : offline`r`nName           : motd-data`r`nVersion        : 1.10-1`r`n" +
               "Depends On     : None`r`nInstalled Size : 29 bytes`r`nArchitecture   : i386`r`n" +
               "Description    : Welcome text`r`n`r`n" +
               "Repository     : offline`r`nName           : motd`r`nVersion        : 1.0-1`r`n" +
               "Depends On     : motd-data>=1.9`r`nInstalled Size : $appSize bytes`r`n" +
               "Architecture   : i386`r`nDescription    : Print the message of the day`r`n`r`nExit 0"
    Test-XosGuest $pm "-Si -r $base motd-data motd" $details
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm $add "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0"
    $installed = $true
    $listing = "offline motd 1.0-1 [installed]`r`noffline motd-data 1.10-1 [installed]`r`nExit 0"
    Test-XosGuest $pm "-Sl -r $base" $listing
    $found = "offline/motd 1.0-1 [installed]`r`n    Print the message of the day`r`nExit 0"
    Test-XosGuest $pm "-Ss -r $base message" $found
    Test-XosGuest $pm "-Q -r $base" "motd 1.0-1`r`nmotd-data 1.10-1`r`nExit 0"
    Test-XosGuest $pm "-Qo -r $base $base/bin/motd" "$base/bin/motd is owned by motd 1.0-1`r`nExit 0"
    Test-XosGuest $pm "-Qoq -r $base $base/bin/motd.txt" "motd-data`r`nExit 0"
    Test-XosGuest $pm "-Qo -r $base $base/a" "error: No package owns $base/a`r`nExit 1"
    $graph = "Name           : motd`r`nVersion        : 1.0-1`r`n" +
             "Depends On     : motd-data>=1.9`r`nRequired By    : None`r`n`r`n" +
             "Name           : motd-data`r`nVersion        : 1.10-1`r`n" +
             "Depends On     : None`r`nRequired By    : motd`r`n`r`nExit 0"
    Test-XosGuest $pm "-Qi -r $base" $graph
    Test-XosGuest $pm "-Qkk -r $base" ("motd: 1 total file, 0 altered files`r`n" +
        "motd-data: 1 total file, 0 altered files`r`nExit 0")
    # The only modified payload is this run's private copy. Replace the
    # final LF with '!' to keep its size and mode identical, then recover.
    $dataPath = "$base/bin/motd.txt"
    $changed = 'Welcome to XilianOS, Cyrene!!'
    Test-XosShell "cp $dataPath $base/b" @('OK')
    Test-XosShell "cat $base/b" @('Welcome to XilianOS, Cyrene!')
    Test-XosShell "write $dataPath $changed" @('OK')
    try {
      Test-XosGuest $pm "-Qk -r $base motd-data" "motd-data: 1 total file, 0 missing files`r`nExit 0"
      Test-XosGuest $pm "-Qkk -r $base motd-data" ("warning: motd-data: $dataPath (checksum mismatch)`r`n" +
          "motd-data: 1 total file, 1 altered file`r`nExit 1")
      Test-XosGuest $pm "-Qqkk -r $base" "motd-data $dataPath`r`nExit 1"
    } finally {
      Test-XosShell "cat $dataPath" @($changed)
      Test-XosShell "rm $dataPath" @('OK')
      Test-XosShell "cp $base/b $dataPath" @('OK')
      Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
      Test-XosShell "rm $base/b" @('OK')
    }
    Test-XosGuest $pm "-Qqkk -r $base" "Exit 0"
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm $add "error: already installed: motd`r`nExit 1"
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
  } finally {
    if ($installed) {
      Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
      Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
      Test-XosShell "ls $base/db/local" @('(empty)')
      Test-XosShell "ls $base/bin" @('(empty)')
    }
    # Only remove exclusive copies positively acknowledged in this run.
    if ($dataCopy) { Test-XosShell "rm $repo/data.pkg.tar" @('OK') }
    if ($appCopy) { Test-XosShell "rm $repo/app.pkg.tar.gz" @('OK') }
    if ($folder) { Test-XosShell "rmdir $repo" @('OK') }
    if ($two) { Test-XosGuest $consumer "clean $other" "Fixture removed`r`nExit 0" }
    if ($one) { Test-XosGuest $provider "clean $token" "Fixture removed`r`nExit 0" }
  }
  Test-XosShell "ls $second" @('Not found')
  Test-XosShell "ls $base" @('Not found')
}

# The entire linux :uart command is 63 characters. Copy the two verified
# inputs to an exclusively created short directory instead of changing
# the caller's working directory or overwriting a fixed archive path.
function Test-XosLocalGroup([string]$AppArchive) {
  $short = '/ram/' + [guid]::NewGuid().ToString('N').Substring(0,3)
  $install = "-Ur$base --noconfirm $short/a"
  $created = $copiedApp = $copiedData = $installed = $false
  try {
    Test-XosShell "mkdir $short" @('OK')
    $created = $true
    Test-XosShell "cp $AppArchive $short/a" @('OK')
    $copiedApp = $true
    Test-XosShell "cp $base/a $short/b" @('OK')
    $copiedData = $true
    # Preview with a lock marker owned by this fixture. A failed plan must
    # leave neither partial output nor a change to the marker or install tree.
    $bytes = (Get-Item -LiteralPath "$root/build/motd-data-1.10-1-i386.pkg.tar").Length
    Test-XosShell "write $base/db/db.lck held" @('OK')
    try {
      Test-XosGuest $pm "-Upr$base $short/a" ("error: motd requires motd-data>=1.9`r`n" +
          "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1")
      Test-XosGuest $pm "-Upr$base $short/a $short/b" "$short/b`r`n$short/a`r`nExit 0"
      Test-XosGuest $pm "-Upr$base --print-format=%n:%s $short/b" "motd-data:$bytes`r`nExit 0"
    } finally {
      Test-XosShell "cat $base/db/db.lck" @('held')
      Test-XosShell "rm $base/db/db.lck" @('OK')
    }
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    Write-Output 'XILIANOS LIVE PACMAN ARCHIVE PRINT PASS'
    Test-XosGuest $pm "$install $short/a" "error: '$short/a': duplicate target`r`nExit 1"
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    # A direct archive can be marked automatic even without a consumer.
    Test-XosGuest $pm "-Ur$base --noconfirm --asdeps $short/b" "installed motd-data 1.10-1`r`nExit 0"
    try {
      Test-XosGuest $pm "-Qdtq -r $base" "motd-data`r`nExit 0"
    } finally {
      Test-XosGuest $pm "-R --noconfirm -r $base motd-data" "removed motd-data 1.10-1`r`nExit 0"
    }
    Test-XosGuest $pm "$install $short/b" "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0"
    $installed = $true
    Test-XosGuest $pm "-Qeq -r $base" "motd`r`nmotd-data`r`nExit 0"
    Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
    Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
    Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
  } finally {
    if ($installed) {
      Test-XosGuest $pm "-R --noconfirm -r $base motd-data motd" (
          "removed motd 1.0-1`r`nremoved motd-data 1.10-1`r`nExit 0")
      Test-XosShell "ls $base/db/db.lck" @('Not found')
      Test-XosShell "ls $base/db/local" @('(empty)')
      Test-XosShell "ls $base/bin" @('(empty)')
    }
    if ($copiedData) { Test-XosShell "rm $short/b" @('OK') }
    if ($copiedApp) { Test-XosShell "rm $short/a" @('OK') }
    if ($created) { Test-XosShell "rmdir $short" @('OK') }
  }
  Test-XosShell "ls $short" @('Not found')
  Write-Output 'XILIANOS LIVE PACMAN MULTI-ARCHIVE PASS'
}

# Three separate trees hold the input archives. Only the first receives
# packages. Check each installed payload against the original before removal.
# The on-board negative tests never exhaust RAMFS or modify other packages.
function Test-XosMultiSync {
  $ids = @($token, [guid]::NewGuid().ToString('N').Substring(0,8),
           [guid]::NewGuid().ToString('N').Substring(0,8))
  $inputs = @($provider, $consumer, $machineGzip)
  $names = @('data.pkg.tar', 'app.pkg.tar.gz', 'arch.pkg.tar.gz')
  $repo = "$base/repo"
  $ready = $copied = 0
  $installed = $pairInstalled = $folder = $false
  $add = "-S --noconfirm -r $base motd"
  $remove = "-R --noconfirm -r $base"
  try {
    foreach ($inputFile in $inputs) {
      Test-XosGuest $inputFile "init $($ids[$ready])" "Archive ready`r`nExit 0"
      ++$ready
    }
    # The archive queries run on the board before the repository exists.
    $appSize = Get-XosMotdSize
    $app = "/ram/t$($ids[1])/a"
    $machine = "/ram/t$($ids[2])/a"
    Test-XosGuest $pm "-Qp $base/a $app" "motd-data 1.10-1`r`nmotd 1.0-1`r`nExit 0"
    Test-XosGuest $pm "--query --file --quiet $machine" "machine`r`nExit 0"
    Test-XosGuest $pm "-Qpil -r $base $app" ("Name           : motd`r`nVersion        : 1.0-1`r`n" +
        "Depends On     : motd-data>=1.9`r`nInstalled Size : $appSize bytes`r`n" +
        "Architecture   : i386`r`nDescription    : Print the message of the day`r`n`r`n" +
        "motd $base/bin/motd`r`nExit 0")
    Test-XosGuest $pm "-Qplq -r $base $machine" "$base/bin/machine`r`nExit 0"
    Test-XosGuest $pm "-Qp $base/db $base/a" (
        "error: cannot load package archive: $base/db`r`nmotd-data 1.10-1`r`nExit 1")
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    if ($GroupRemove) { Test-XosLocalGroup $app }
    Test-XosShell "mkdir $repo" @('OK')
    $folder = $true
    foreach ($name in $names) {
      Test-XosShell "cp /ram/t$($ids[$copied])/a $repo/$name" @('OK')
      ++$copied
    }
    # A marker inside this test's private database stands in for a writer.
    # Never touch the resident lock or another session's package tree.
    Test-XosShell "write $base/db/db.lck held" @('OK')
    try {
      Test-XosGuest $pm "-Sp -r $base motd missing" "error: target not found: missing`r`nExit 1"
      Test-XosGuest $pm "--sync --print -r $base motd machine" (
          "$repo/data.pkg.tar`r`n$repo/app.pkg.tar.gz`r`n$repo/arch.pkg.tar.gz`r`nExit 0")
    } finally {
      Test-XosShell "cat $base/db/db.lck" @('held')
      Test-XosShell "rm $base/db/db.lck" @('OK')
    }
    $dataBytes = (Get-Item -LiteralPath "$root/build/motd-data-1.10-1-i386.pkg.tar").Length
    $appBytes = (Get-Item -LiteralPath "$root/build/motd-1.0-1-i386.pkg.tar.gz").Length
    Test-XosGuest $pm "-Spr$base --print-format=%n:%v:%s motd" (
        "motd-data:1.10-1:$dataBytes`r`nmotd:1.0-1:$appBytes`r`nExit 0")
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    Test-XosGuest $pm "$add missing" "error: target not found: missing`r`nExit 1"
    Test-XosGuest $pm "$add motd" "error: duplicate target: motd`r`nExit 1"
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $base/db/local" @('(empty)')
    Test-XosShell "ls $base/bin" @('(empty)')
    if ($GroupRemove) {
      # This time only the app is named, but its provider must be explicit too.
      Test-XosGuest $pm "-Spr$base --asdeps --asexplicit motd" (
          "error: invalid option: conflicting install reasons`r`nExit 1")
      Test-XosGuest $pm "-Sr$base --noconfirm --asexplicit motd" (
          "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0")
      try {
        Test-XosGuest $pm "-Qeq -r $base" "motd`r`nmotd-data`r`nExit 0"
        Test-XosGuest $pm "-Qd -r $base" 'Exit 1'
        if ($Recursive) {
          Test-XosGuest $pm "-Rsp -r $base motd" "motd-1.0-1`r`nExit 0"
        }
      } finally {
        Test-XosGuest $pm "$remove motd-data motd" (
            "removed motd 1.0-1`r`nremoved motd-data 1.10-1`r`nExit 0")
      }
      Test-XosShell "ls $base/db/db.lck" @('Not found')
      Test-XosShell "ls $base/db/local" @('(empty)')
      Test-XosShell "ls $base/bin" @('(empty)')
      Write-Output 'XILIANOS LIVE PACMAN INSTALL REASON OVERRIDES PASS'
    }
    Test-XosGuest $pm "$add machine" ("installed motd-data 1.10-1`r`n" +
        "installed motd 1.0-1`r`ninstalled machine 1.0-1`r`nExit 0")
    $installed = $pairInstalled = $true
    Test-XosGuest $pm "--query --explicit -r $base" "machine 1.0-1`r`nmotd 1.0-1`r`nExit 0"
    Test-XosGuest $pm "-Qdt -r $base" 'Exit 1'
    Test-XosGuest $pm "-Sp --needed -r $base motd machine" 'Exit 0'
    # Cluster -S and -r to fit the complete 63-character UART command.
    Test-XosGuest $pm "-Sr$base --noconfirm --needed motd machine" (
        "warning: motd-1.0-1 is up to date -- skipping`r`n" +
        "warning: machine-1.0-1 is up to date -- skipping`r`n there is nothing to do`r`nExit 0")
    Test-XosGuest $pm "-Qkk -r $base" ("machine: 1 total file, 0 altered files`r`n" +
        "motd: 1 total file, 0 altered files`r`nmotd-data: 1 total file, 0 altered files`r`nExit 0")
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
    Test-XosShell "linux $base/bin/machine -m" @('i386', 'Exit 0')
    if ($GroupRemove) {
      # Expose the dependency as an orphan, then restore the app for
      # the removal tests. Limit both operations to this private root.
      Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
      try {
        Test-XosGuest $pm "-Qdt -r $base" "motd-data 1.10-1`r`nExit 0"
      } finally {
        Test-XosGuest $pm $add "installed motd 1.0-1`r`nExit 0"
      }
      Test-XosGuest $pm "-Qdt -r $base" 'Exit 1'
      # Compare the removal plan to the later commit. The reader must not
      # disturb the private lock or report the compressed archive size.
      Test-XosShell "write $base/db/db.lck held" @('OK')
      try {
        Test-XosGuest $pm "--query --deps -r $base" "motd-data 1.10-1`r`nExit 0"
        Test-XosGuest $pm "-Rp -r $base motd-data" (
            "error: motd requires motd-data>=1.9`r`n" +
            "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1")
        Test-XosGuest $pm "--remove --print -r $base motd-data motd" (
            "motd-1.0-1`r`nmotd-data-1.10-1`r`nExit 0")
        Test-XosGuest $pm "-Rpr$base --print-format=%r:%n:%s motd" "local:motd:$appSize`r`nExit 0"
        if ($Recursive) {
          Test-XosGuest $pm "-Rsp -r $base motd" "motd-1.0-1`r`nmotd-data-1.10-1`r`nExit 0"
        }
      } finally {
        Test-XosShell "cat $base/db/db.lck" @('held')
        Test-XosShell "rm $base/db/db.lck" @('OK')
      }
      if ($Recursive) {
        Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
        Test-XosGuest $pm "-Rs --noconfirm -r $base motd" (
            "removed motd 1.0-1`r`nremoved motd-data 1.10-1`r`nExit 0")
        $pairInstalled = $false
        Test-XosGuest $pm "-Q -r $base" "machine 1.0-1`r`nExit 0"
        Test-XosShell "ls $base/bin/motd" @('Not found')
        Test-XosShell "ls $base/bin/motd.txt" @('Not found')
        Test-XosShell "ls $base/db/db.lck" @('Not found')
        Test-XosShell "linux $base/bin/machine -m" @('i386', 'Exit 0')
        Test-XosGuest $pm $add "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0"
        $pairInstalled = $true
        Test-XosGuest $pm "-Qdq -r $base" "motd-data`r`nExit 0"
        Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
      }
      Write-Output 'XILIANOS LIVE PACMAN INSTALL REASONS AND ORPHANS PASS'
      Test-XosGuest $pm "-R -r $base motd-data motd" (
          "error: invalid option: specify --noconfirm and at least one package name`r`nExit 1")
      Test-XosGuest $pm "$remove motd motd" "error: 'motd': duplicate target`r`nExit 1"
      Test-XosGuest $pm "$remove motd-data machine" ("error: motd requires motd-data>=1.9`r`n" +
          "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1")
      Test-XosShell "ls $base/db/db.lck" @('Not found')
      Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
    }
  } finally {
    if ($installed) {
      Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
      if ($pairInstalled) {
        Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
        Test-XosGuest $provider "check $token" "Payload verified`r`nExit 0"
      }
      Test-XosGuest $pm "$remove machine" "removed machine 1.0-1`r`nExit 0"
      if ($pairInstalled -and $GroupRemove) {
        Test-XosGuest $pm "$remove motd-data motd" ("removed motd 1.0-1`r`n" +
            "removed motd-data 1.10-1`r`nExit 0")
        Test-XosShell "ls $base/db/db.lck" @('Not found')
      } elseif ($pairInstalled) {
        Test-XosGuest $pm "$remove motd" "removed motd 1.0-1`r`nExit 0"
        Test-XosGuest $pm "$remove motd-data" "removed motd-data 1.10-1`r`nExit 0"
      }
      Test-XosShell "ls $base/db/local" @('(empty)')
      Test-XosShell "ls $base/bin" @('(empty)')
    }
    while ($copied -gt 0) {
      --$copied
      Test-XosShell "rm $repo/$($names[$copied])" @('OK')
    }
    if ($folder) { Test-XosShell "rmdir $repo" @('OK') }
    while ($ready -gt 0) {
      --$ready
      Test-XosGuest $inputs[$ready] "clean $($ids[$ready])" "Fixture removed`r`nExit 0"
    }
  }
  foreach ($id in $ids) { Test-XosShell "ls /ram/t$id" @('Not found') }
}

# Install the original pair. A later update to motd-data now requires
# motd-news, an archive that was not installed or explicitly requested.
function Test-XosAutoDeps {
  $ids = @($token)
  for ($i = 1; $i -lt $fixtures.Count; ++$i) {
    $ids += [guid]::NewGuid().ToString('N').Substring(0,8)
  }
  $repo = "$base/repo"
  $names = @('base.pkg.tar', 'old.pkg.tar.gz', 'app.pkg.tar.gz', 'data.pkg.tar.gz', 'news.pkg.tar.gz')
  $ready = $copied = $first = 0
  $folder = $installed = $updated = $dataUpdated = $false
  $refused = "error: motd-data requires motd-news=1.0-1`r`n" +
             "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1"
  $preview = if ($ByName) { "-Sp -r $base motd-data" } else { "-Sup -r $base" }
  $commit = if ($ByName) { "-S --noconfirm -r $base motd-data" } else { "-Su --noconfirm -r $base" }
  try {
    foreach ($fixture in $fixtures) {
      Test-XosGuest $fixture "init $($ids[$ready])" "Archive ready`r`nExit 0"
      ++$ready
    }
    Test-XosShell "mkdir $repo" @('OK')
    $folder = $true
    while ($copied -lt $names.Count) {
      Test-XosShell "cp /ram/t$($ids[$copied])/a $repo/$($names[$copied])" @('OK')
      ++$copied
      if ($copied -eq 2) {
        Test-XosGuest $pm "-S --noconfirm -r $base motd" "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0"
        $installed = $true
        while ($first -lt $copied) {
          Test-XosShell "rm $repo/$($names[$first])" @('OK')
          ++$first
        }
      } elseif ($copied -eq 4) {
        Test-XosGuest $pm $preview $refused
        Test-XosGuest $pm $commit $refused
        Test-XosShell "ls $base/db/db.lck" @('Not found')
        Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
        Test-XosShell "linux $base/bin/motd -n" @('Usage: motd', 'Exit 2')
      }
    }
    Test-XosGuest $pm "-Qu -r $base" "motd 1.0-1 -> 1.2-1`r`nmotd-data 1.10-1 -> 1.12-1`r`nExit 0"
    Test-XosShell "write $base/db/db.lck held" @('OK')
    try {
      if ($ByName) {
        Test-XosGuest $pm "-Spr$base --print-format=%n-%v motd-data" (
          "motd-news-1.0-1`r`nmotd-data-1.12-1`r`nExit 0")
        Test-XosGuest $pm "-Sp -r $base motd" ("error: motd requires motd-data=1.12-1`r`n" +
          "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1")
      } else {
        Test-XosGuest $pm "-Supr$base --print-format=%n-%v" (
          "motd-news-1.0-1`r`nmotd-data-1.12-1`r`nmotd-1.2-1`r`nExit 0")
      }
      Test-XosShell "cat $base/db/db.lck" @('held')
    } finally {
      Test-XosShell "rm $base/db/db.lck" @('OK')
    }
    Test-XosShell "ls $base/bin/news.txt" @('Not found')
    if ($ByName) {
      Test-XosGuest $pm $commit "installed motd-news 1.0-1`r`nupgraded motd-data 1.12-1`r`nExit 0"
      $dataUpdated = $true
      Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
      Test-XosGuest $pm "-Qu -r $base" "motd 1.0-1 -> 1.2-1`r`nExit 0"
      Test-XosGuest $pm "-Qdq -r $base" "motd-data`r`nmotd-news`r`nExit 0"
      Test-XosShell "linux $base/bin/motd -n" @('Usage: motd', 'Exit 2')
      Test-XosGuest $pm "-S --noconfirm -r $base motd" "upgraded motd 1.2-1`r`nExit 0"
    } else {
      Test-XosGuest $pm $commit "installed motd-news 1.0-1`r`nupgraded motd-data 1.12-1`r`nupgraded motd 1.2-1`r`nExit 0"
    }
    $updated = $true
    Test-XosGuest $pm "-Qd -r $base" "motd-data 1.12-1`r`nmotd-news 1.0-1`r`nExit 0"
    Test-XosGuest $pm "-Qdt -r $base" 'Exit 1'
    Test-XosGuest $pm "-Qe -r $base" "motd 1.2-1`r`nExit 0"
    Test-XosGuest $pm "-Qo -r $base $base/bin/news.txt" (
      "$base/bin/news.txt is owned by motd-news 1.0-1`r`nExit 0")
    Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
    Test-XosGuest $pm "-Sup -r $base" 'Exit 0'
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    foreach ($verify in $splitChecks) {
      Test-XosGuest $verify "check $token" "Payload verified`r`nExit 0"
    }
    Test-XosShell "linux $base/bin/motd -n" @('News supplied by motd-news 1.0-1.', 'Exit 0')
  } finally {
    if ($installed) {
      $removed = if ($updated -or $dataUpdated) {
        $version = if ($updated) { '1.2-1' } else { '1.0-1' }
        "removed motd $version`r`nremoved motd-data 1.12-1`r`nremoved motd-news 1.0-1`r`nExit 0"
      } else {
        "removed motd 1.0-1`r`nremoved motd-data 1.10-1`r`nExit 0"
      }
      Test-XosGuest $pm "-Rs --noconfirm -r $base motd" $removed
    }
    while ($first -lt $copied) {
      Test-XosShell "rm $repo/$($names[$first])" @('OK')
      ++$first
    }
    if ($folder) { Test-XosShell "rmdir $repo" @('OK') }
    while ($ready -gt 0) {
      --$ready
      Test-XosGuest $fixtures[$ready] "clean $($ids[$ready])" "Fixture removed`r`nExit 0"
    }
  }
  foreach ($id in $ids) { Test-XosShell "ls /ram/t$id" @('Not found') }
}

function Test-XosUpgrade {
  $ids = @($token)
  for ($i = 1; $i -lt $fixtures.Count; ++$i) {
    $ids += [guid]::NewGuid().ToString('N').Substring(0,8)
  }
  $paths = @($ids | ForEach-Object { "/ram/t$_" })
  $install = "-U --noconfirm -r $base"
  $updateApp = if ($ByName) { "-S --noconfirm -r $base motd" } else { "$install $($paths[3])/a" }
  $updateData = if ($ByName) { "-S --needed --noconfirm -r $base motd-data" } else { "$install $($paths[2])/a" }
  $remove = "-R --noconfirm -r $base"
  $refused = "error: motd requires motd-data=1.11-1`r`n" +
             "error: failed to prepare transaction (could not satisfy dependencies)`r`nExit 1"
  $ready = 0
  $appVersion = $dataVersion = $null
  $checkData = $originalData
  $checkApp = $originalApp
  $repo = "$base/repo"
  $folder = $appCopy = $dataCopy = $false
  try {
    foreach ($fixture in $fixtures) {
      Test-XosGuest $fixture "init $($ids[$ready])" "Archive ready`r`nExit 0"
      ++$ready
    }
    if ($ByName) {
      # Only motd is named. Track each temporary archive separately
      # until the initial install has completed in this private root.
      Test-XosShell "mkdir $repo" @('OK')
      $folder = $true
      $seedData = $seedApp = $false
      try {
        Test-XosShell "cp $base/a $repo/base.pkg.tar" @('OK')
        $seedData = $true
        Test-XosShell "cp $($paths[1])/a $repo/initial.pkg.tar.gz" @('OK')
        $seedApp = $true
        Test-XosGuest $pm $updateApp "installed motd-data 1.10-1`r`ninstalled motd 1.0-1`r`nExit 0"
        $dataVersion = '1.10-1'
        $appVersion = '1.0-1'
      } finally {
        if ($seedApp) { Test-XosShell "rm $repo/initial.pkg.tar.gz" @('OK') }
        if ($seedData) { Test-XosShell "rm $repo/base.pkg.tar" @('OK') }
      }
      Test-XosGuest $pm "-Qd -r $base" "motd-data 1.10-1`r`nExit 0"
    } else {
      Test-XosGuest $pm "$install $base/a" "installed motd-data 1.10-1`r`nExit 0"
      $dataVersion = '1.10-1'
      Test-XosGuest $pm "$install $($paths[1])/a" "installed motd 1.0-1`r`nExit 0"
      $appVersion = '1.0-1'
    }
    # A local query must still see descriptions after removing both seed
    # archives. A held lock must survive the read-only search unchanged.
    Test-XosShell "write $base/db/db.lck held" @('OK')
    try {
      Test-XosGuest $pm "-Qs -r $base MoTD DAY" "local/motd 1.0-1`r`n    Print the message of the day`r`nExit 0"
      Test-XosGuest $pm "--query --search -qr$base welcome" "motd-data`r`nExit 0"
      Test-XosShell "cat $base/db/db.lck" @('held')
    } finally {
      Test-XosShell "rm $base/db/db.lck" @('OK')
    }
    Test-XosGuest $pm "-Qtq -r $base" "motd`r`nExit 0"
    if (!$folder) {
      Test-XosShell "mkdir $repo" @('OK')
      $folder = $true
    }
    Test-XosShell "cp $($paths[3])/a $repo/app.pkg.tar.gz" @('OK')
    $appCopy = $true
    Test-XosGuest $pm "-Qm -r $base" "motd-data 1.10-1`r`nExit 0"
    Test-XosShell "cp $($paths[2])/a $repo/data.pkg.tar.gz" @('OK')
    $dataCopy = $true
    Test-XosGuest $pm "-Qu -r $base" "motd 1.0-1 -> 1.1-1`r`nmotd-data 1.10-1 -> 1.11-1`r`nExit 0"
    Test-XosGuest $pm "-Qutq -r $base" "motd`r`nExit 0"
    if ($ByName) { Test-XosGuest $pm "-Qduq -r $base" "motd-data`r`nExit 0" }
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    if (!$ByName) {
      Test-XosGuest $pm "-Upr$base $($paths[3])/a" $refused
      Test-XosGuest $pm "-Upr$base $($paths[2])/a" "$($paths[2])/a`r`nExit 0"
      Test-XosShell "ls $base/bin/news.txt" @('Not found')
    }
    if ($AsDeps) { $updateApp = "-Sr$base --asdeps --noconfirm motd" }
    # Only the newer offline packages mention news at this point.
    Test-XosGuest $pm "-Ssq -r $base news" "motd`r`nmotd-data`r`nExit 0"
    Test-XosGuest $pm "-Qsq -r $base news" 'Exit 1'
    Test-XosGuest $pm $updateApp $refused
    Test-XosGuest $pm "-Qsq -r $base day" "motd`r`nExit 0"
    if ($AsDeps) { Test-XosGuest $pm "-Qe -r $base" "motd 1.0-1`r`nExit 0" }
    Test-XosGuest $pm "-Quq -r $base" "motd`r`nmotd-data`r`nExit 0"
    Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
    Test-XosShell "linux $base/bin/motd" @('Welcome to XilianOS, Cyrene!', 'Exit 0')
    Test-XosShell "linux $base/bin/motd -n" @('Usage: motd', 'Exit 2')
    if ($SysUpgrade) {
      Test-XosShell "write $base/db/db.lck held" @('OK')
      try {
        Test-XosGuest $pm "-Sup -r $base" "$repo/data.pkg.tar.gz`r`n$repo/app.pkg.tar.gz`r`nExit 0"
        Test-XosGuest $pm "-Supr$base --print-format=%n-%v" "motd-data-1.11-1`r`nmotd-1.1-1`r`nExit 0"
        Test-XosShell "cat $base/db/db.lck" @('held')
      } finally {
        Test-XosShell "rm $base/db/db.lck" @('OK')
      }
      Test-XosGuest $pm "-Su --noconfirm -r $base" "upgraded motd-data 1.11-1`r`nupgraded motd 1.1-1`r`nExit 0"
      $dataVersion = '1.11-1'
      $checkData = $newData
    } else {
      Test-XosGuest $pm $updateData "upgraded motd-data 1.11-1`r`nExit 0"
      $dataVersion = '1.11-1'
      $checkData = $newData
      Test-XosGuest $pm "-Qs -r $base news" "local/motd-data 1.11-1`r`n    Welcome text and news`r`nExit 0"
      Test-XosGuest $pm "-Qu -r $base" "motd 1.0-1 -> 1.1-1`r`nExit 0"
      Test-XosShell "linux $base/bin/motd" @('Welcome back to XilianOS, Cyrene!', 'Exit 0')
      if (!$ByName) {
        Test-XosGuest $pm "-Upr$base $($paths[3])/a" "$($paths[3])/a`r`nExit 0"
        Test-XosShell "linux $base/bin/motd -n" @('Usage: motd', 'Exit 2')
      }
      Test-XosGuest $pm $updateApp "upgraded motd 1.1-1`r`nExit 0"
    }
    $appVersion = '1.1-1'
    $checkApp = $newApp
    if ($SysUpgrade) {
      Test-XosGuest $pm "-Sup -r $base" 'Exit 0'
      Test-XosGuest $pm "-Su --noconfirm -r $base" " there is nothing to do`r`nExit 0"
      Test-XosGuest $pm "-Qkk -r $base motd" "motd: 1 total file, 0 altered files`r`nExit 0"
    }
    if ($ByName) {
      Test-XosGuest $pm $updateData ("warning: motd-data-1.11-1 is up to date -- skipping`r`n" +
                                     " there is nothing to do`r`nExit 0")
      Test-XosGuest $pm $updateApp "error: already installed: motd`r`nExit 1"
      if ($AsDeps) {
        Test-XosGuest $pm "-Qd -r $base" "motd 1.1-1`r`nmotd-data 1.11-1`r`nExit 0"
        Test-XosGuest $pm "-Qdt -r $base" "motd 1.1-1`r`nExit 0"
        Test-XosGuest $pm "-Qe -r $base" 'Exit 1'
        Write-Output 'XILIANOS LIVE PACMAN UPGRADE OVERRIDE PASS'
      } else {
        Test-XosGuest $pm "-Qd -r $base" "motd-data 1.11-1`r`nExit 0"
        Test-XosGuest $pm "-Qe -r $base" "motd 1.1-1`r`nExit 0"
      }
      Write-Output 'XILIANOS LIVE PACMAN UPGRADE REASON PASS'
    }
    Test-XosGuest $pm "-Qu -r $base" "Exit 1"
    if (!$ByName) {
      Test-XosGuest $pm "-Upr$base $($paths[4])/a" $refused
      Write-Output 'XILIANOS LIVE PACMAN UPGRADE PRINT PASS'
    }
    Test-XosGuest $pm "$install $($paths[4])/a" $refused
    Test-XosGuest $pm "$install $($paths[1])/a" "error: '$($paths[1])/a': duplicate target`r`nExit 1"
    Test-XosGuest $pm "-Q -r $base" "motd 1.1-1`r`nmotd-data 1.11-1`r`nExit 0"
    Test-XosGuest $pm "-Qk -r $base motd-data" "motd-data: 2 total files, 0 missing files`r`nExit 0"
    Test-XosGuest $pm "-Qkk -r $base motd-data" "motd-data: 2 total files, 0 altered files`r`nExit 0"
    Test-XosShell "ls $base/db/local/motd-1.0-1" @('Not found')
    Test-XosShell "ls $base/db/local/motd-data-1.10-1" @('Not found')
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm "-Qs -r $base news" ("local/motd 1.1-1`r`n    Read the welcome text or news`r`n" +
                                          "local/motd-data 1.11-1`r`n    Welcome text and news`r`nExit 0")
    Test-XosGuest $pm "-Qsq -r $base day" 'Exit 1'
    Test-XosShell "linux $base/bin/motd -n" @('The news file was installed by motd-data 1.11-1.', 'Exit 0')
  } finally {
    if ($appVersion) {
      Test-XosGuest $checkApp "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd" "removed motd $appVersion`r`nExit 0"
    }
    if ($dataVersion) {
      Test-XosGuest $checkData "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm "$remove motd-data" "removed motd-data $dataVersion`r`nExit 0"
    }
    if ($dataCopy) { Test-XosShell "rm $repo/data.pkg.tar.gz" @('OK') }
    if ($appCopy) { Test-XosShell "rm $repo/app.pkg.tar.gz" @('OK') }
    if ($folder) { Test-XosShell "rmdir $repo" @('OK') }
    while ($ready -gt 0) {
      --$ready
      Test-XosGuest $fixtures[$ready] "clean $($ids[$ready])" "Fixture removed`r`nExit 0"
    }
  }
  foreach ($path in $paths) { Test-XosShell "ls $path" @('Not found') }
  Write-Output 'XILIANOS LIVE PACMAN INSTALLED SEARCH PASS'
}

# Stage the exact production pacman ELF under an exclusive RAMFS root.
# Its private initializer and the normal one differ only in the root string.
function Test-XosSelfCheck {
  $local = "$base/db/local/pacman-3.5.4-1"
  $staged = $false
  Test-XosShell "mkdir $base" @('OK')
  try {
    Test-XosGuest $initializer '' "pacman 3.5.4-1 staged in RAMFS`r`nExit 0"
    $staged = $true
    Test-XosShell "linux $base/bin/pacman -Qkk -r $base" @('pacman: 2 total files, 0 altered files','Exit 0')
    Test-XosShell "linux $base/bin/pacman -Qqkk -r $base" @('Exit 0')
    Test-XosShell "linux $base/bin/pacman -Qs -r $base PAC" @('local/pacman 3.5.4-1','    None','Exit 0')
    # Preserve size and mode. Only the new fixture's config is changed.
    Test-XosShell "write $base/pm.conf #different" @('OK')
    Test-XosShell "linux $base/bin/pacman -Qqkk -r $base" @("pacman $base/pm.conf",'Exit 1')
    Test-XosShell "ls $base/db/db.lck" @('Not found')
  } finally {
    if ($staged) {
      foreach ($file in "$base/bin/pacman", "$base/pm.conf", "$local/desc", "$local/files") {
        Test-XosShell "rm $file" @('OK')
      }
      foreach ($dir in $local, "$base/db/local", "$base/db", "$base/bin") {
        Test-XosShell "rmdir $dir" @('OK')
      }
    }
    Test-XosShell "rmdir $base" @('OK')
  }
  Test-XosShell "ls $base" @('Not found')
}

$options = @()
$guests = @($pm, $carrier, $verifier)
if ($Dependencies -or $Sync) {
  $options += '--motd'
  $provider = "$root/build/pm_motd_data.elf"
  $consumer = "$root/build/pm_motd_gzip.elf"
  $checkApp = "$root/build/pm_motd.elf"
  $guests = @($pm, $provider, $consumer, $checkApp)
}
if ($Multi) {
  & python -B "$root/scripts/pacman_demo.py"
  if ($LASTEXITCODE) { throw 'Machine fixture build failed' }
  $machineGzip = "$root/build/pm_deliver_gzip.elf"
  $guests += @($machineGzip, $verifier)
}
if ($Upgrade) {
  $options += '--upgrade'
  $originalData = "$root/build/pm_motd_data.elf"
  $originalApp = "$root/build/pm_motd.elf"
  $newData = "$root/build/pm_data_next.elf"
  $newApp = "$root/build/pm_app_next.elf"
  $fixtures = @($originalData, "$root/build/pm_motd_gzip.elf", "$root/build/pm_data_next_gzip.elf",
                "$root/build/pm_app_next_gzip.elf", "$root/build/pm_data_conflict_gzip.elf")
  $guests = @($pm, $originalApp, $newData, $newApp) + $fixtures
  if ($AutoDeps) {
    $splitChecks = @("$root/build/pm_split_app.elf", "$root/build/pm_split_data.elf",
                     "$root/build/pm_split_news.elf")
    $fixtures = @($originalData, "$root/build/pm_motd_gzip.elf", "$root/build/pm_split_app_gzip.elf",
                  "$root/build/pm_split_data_gzip.elf", "$root/build/pm_split_news_gzip.elf")
    $guests = @($pm) + $splitChecks + $fixtures
  }
}
if ($Tools) { $options += '--tools' }
if ($SelfCheck) {
  $build = @(& pwsh -NoProfile -File "$root/scripts/stage_pacman.ps1" -BuildOnly -FixtureToken $token)
  Write-Output $build
  if ($LASTEXITCODE -or !$build.Count) { throw 'Fixture build failed' }
  $initializer = $build[-1]
  $guests = @($pm, $initializer)
} else {
  & python -B "$root/scripts/pacman_demo.py" @options
  if ($LASTEXITCODE) { throw 'Demo build failed' }
  & python -B "$root/scripts/build_pacman.py"
  if ($LASTEXITCODE) { throw 'Pacman build failed' }
}
$hashes = @{}
foreach ($file in $guests | Select-Object -Unique) {
  $hashes[$file] = (Get-FileHash -LiteralPath $file).Hash
  Write-Output "$file SHA256 $($hashes[$file])"
}
$status = @(Invoke-XosShell @('ui status'))
if ($status.Count -ne 2 -or $status[0] -cne 'ui status' -or
    $status[1] -cnotin @('UI Shell', $homeView)) { throw 'Expected idle shell or HD Files home' }
if ($Dependencies -or $Upgrade -or $Sync -or $SelfCheck) {
  try {
    Test-XosShell 'cat /ram/pm.conf' @('[options]')
    if ($SelfCheck) { Test-XosSelfCheck }
    elseif ($Multi) { Test-XosMultiSync }
    elseif ($Sync) { Test-XosSync }
    elseif ($AutoDeps) { Test-XosAutoDeps }
    elseif ($Upgrade) { Test-XosUpgrade }
    else { Test-XosDependencies }
  } finally {
    if ($status[1] -ceq $homeView) { Test-XosShell 'gui' @($homeView) }
    Test-XosShell 'ui status' @($status[1])
  }
  if ($SelfCheck) { Write-Output 'XILIANOS LIVE PACMAN SELF CHECK PASS' }
  elseif ($GroupRemove) { Write-Output 'XILIANOS LIVE PACMAN MULTI-REMOVE PASS' }
  elseif ($Multi) { Write-Output 'XILIANOS LIVE PACMAN MULTI-TARGET SYNC PASS' }
  elseif ($Sync) { Write-Output 'XILIANOS LIVE PACMAN OFFLINE SYNC PASS' }
  elseif ($AutoDeps -and $ByName) { Write-Output 'XILIANOS LIVE PACMAN NAMED DEPENDENCIES PASS' }
  elseif ($AutoDeps) { Write-Output 'XILIANOS LIVE PACMAN AUTO DEPENDENCIES PASS' }
  elseif ($SysUpgrade) { Write-Output 'XILIANOS LIVE PACMAN SYSUPGRADE PASS' }
  elseif ($ByName) { Write-Output 'XILIANOS LIVE PACMAN NAMED UPGRADE PASS' }
  elseif ($Upgrade) { Write-Output 'XILIANOS LIVE PACMAN UPGRADE PASS' }
  else { Write-Output 'XILIANOS LIVE PACMAN DEPENDENCIES PASS' }
  if ($Recursive) { Write-Output 'XILIANOS LIVE PACMAN RECURSIVE REMOVE PASS' }
  return
}
$created = $false
$installed = $false
$remove = "-R --noconfirm -r $base $package"
try {
  Test-XosShell 'cat /ram/pm.conf' @('[options]')
  Test-XosGuest $carrier "init $token" "Archive ready`r`nExit 0"
  $created = $true
  $add = "-U --noconfirm -r $base $base/a"
  Test-XosGuest $pm $add "installed $package 1.0-1`r`nExit 0"
  $installed = $true
  if ($Database) {
    # -D uses the same production ELF. Old kernels must refuse a real
    # change, with a specific ENOSYS diagnostic and no unlink of desc.
    $record = "$base/db/local/machine-1.0-1"
    $manual = "-Dr$base --asexplicit --noconfirm machine"
    $auto = "-Dr$base --asdeps --noconfirm machine"
    $explicit = "machine: install reason has been set to 'explicitly installed'`r`nExit 0"
    $dependency = "machine: install reason has been set to 'installed as dependency'`r`nExit 0"
    Test-XosGuest $pm $manual $explicit
    Test-XosShell "write $record/.reason held" @('OK')
    try {
      Test-XosGuest $pm $auto (
          "error: could not set install reason for package machine (could not open database)`r`nExit 1")
    } finally {
      Test-XosShell "cat $record/.reason" @('held')
      Test-XosShell "rm $record/.reason" @('OK')
    }
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosGuest $pm "-Qeq -r $base" "machine`r`nExit 0"
    if ($LegacyRename) {
      Test-XosGuest $pm $auto ("error: kernel lacks rename for database updates`r`n" +
          "error: could not set install reason for package machine (could not update database)`r`nExit 1")
      Test-XosGuest $pm "-Qdtq -r $base" 'Exit 1'
    } else {
      Test-XosGuest $pm $auto $dependency
      Test-XosGuest $pm "-Qdtq -r $base" "machine`r`nExit 0"
      Test-XosGuest $pm "-Qe -r $base" 'Exit 1'
      Test-XosGuest $pm "-Qqkk -r $base" 'Exit 0'
      Test-XosGuest $pm $auto $dependency
      Test-XosGuest $pm $manual $explicit
    }
    Test-XosShell "ls $base/db/db.lck" @('Not found')
    Test-XosShell "ls $record/.reason" @('Not found')
    Test-XosGuest $pm "-Qeq -r $base" "machine`r`nExit 0"
  }
  Test-XosGuest $pm $add "error: '$base/a': duplicate target`r`nExit 1"
  Test-XosGuest $pm "-Q -r $base" "$package 1.0-1`r`nExit 0"
  $listing = @($members | ForEach-Object { "$package $base/bin/$_" })
  Test-XosGuest $pm "-Ql -r $base $package" (($listing + 'Exit 0') -join "`r`n")
  Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
  $summary = if ($Tools) { '4 total files' } else { '1 total file' }
  Test-XosGuest $pm "-Qk -r $base $package" "${package}: $summary, 0 missing files`r`nExit 0"
  Test-XosGuest $pm "-Qqk -r $base $package" "Exit 0"
  Test-XosGuest $pm "-Qkk -r $base $package" "${package}: $summary, 0 altered files`r`nExit 0"
  if ($Tools) {
    $archive = "$root/build/xostools-1.0-1-i386.pkg.tar"
    if ($Gzip) { $archive += '.gz' }
    $bytes = (Get-Item -LiteralPath $archive).Length
    Test-XosShell "linux $base/bin/echo Tang Nano 20K" @('Tang Nano 20K','Exit 0')
    Test-XosShell "linux $base/bin/id" @('uid=1000 gid=1000','Exit 0')
    Test-XosShell "linux $base/bin/uname -m" @('i386','Exit 0')
    Test-XosShell "linux $base/bin/wc -c $base/a" @("$bytes $base/a",'Exit 0')
  } else {
    Test-XosShell "linux $base/bin/machine -m" @('i386','Exit 0')
  }
  Test-XosGuest $pm $remove "removed $package 1.0-1`r`nExit 0"
  $installed = $false
  Test-XosGuest $pm "-Q -r $base $package" "error: package `"$package`" not found`r`nExit 1"
  Test-XosShell "ls $base/bin" @('(empty)')
  Test-XosShell "ls $base/db/local" @('(empty)')
  Test-XosGuest $carrier "clean $token" "Fixture removed`r`nExit 0"
  $created = $false
  Test-XosShell "ls $base" @('Not found')
} finally {
  try {
    # Only act on state this run created and positively acknowledged.
    if ($installed) {
      Test-XosGuest $verifier "check $token" "Payload verified`r`nExit 0"
      Test-XosGuest $pm $remove "removed $package 1.0-1`r`nExit 0"
    }
    if ($created) { Test-XosGuest $carrier "clean $token" "Fixture removed`r`nExit 0" }
  } finally {
    if ($status[1] -ceq $homeView) { Test-XosShell 'gui' @($homeView) }
    Test-XosShell 'ui status' @($status[1])
  }
}
if ($Tools) { Write-Output 'XILIANOS LIVE PACMAN MULTI-FILE PASS' }
if ($Gzip) { Write-Output 'XILIANOS LIVE PACMAN GZIP PASS' }
if ($LegacyRename) { Write-Output 'XILIANOS LIVE PACMAN DATABASE LEGACY REJECTION PASS' }
elseif ($Database) { Write-Output 'XILIANOS LIVE PACMAN DATABASE RENAME PASS' }
Write-Output 'XILIANOS LIVE PACMAN TRANSACTION PASS'
