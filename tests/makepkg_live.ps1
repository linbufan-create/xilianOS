#requires -Version 7.2
# SPDX-License-Identifier: GPL-3.0-only
# Attach to an idle, already staged session. Use only this run's private root.
param([Parameter(Mandatory)][ValidatePattern('^COM[1-9][0-9]*\z')][string]$Port,
      [ValidateSet('vercmp','xosdyn','xostext','hello','xdump','urlencode','grepcidr','ddate','minised','hexd','csvquote','qprint','fex','bgrep','pmclient','aur')][string]$Package = 'vercmp')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pm = "$root/build/pacman.elf"
$Package = $Package.ToLowerInvariant()
$carrier = "$root/build/pm_$Package.elf"
$homeView = 'UI GUI Home Files [HD]'
$token = [guid]::NewGuid().ToString('N').Substring(0,8)
$base = "/ram/t$token"
$batch = $Package -ceq 'aur'
if ($batch) {
  # A fixed list keeps both guest commands within the 63-byte shell limit.
  $names = 'hello urlencode xdump'
  $labels = 'hello 2.12.3-1','urlencode 1.6.0-1','xdump 1.0.0-1'
  $listing = ($labels | ForEach-Object { "offline $_" }) -join "`r`n"
  $integrity = ($names.Split(' ') | ForEach-Object { "$($_): 1 total file, 0 altered files" }) -join "`r`n"
} elseif ($Package -ceq 'xosdyn') {
  $label = 'xosdyn 1.0-1'
  $listing = "xosdyn $base/bin/dyn`r`nxosdyn $base/bin/ld-xos`r`nxosdyn $base/bin/libsum.so"
  $integrity = 'xosdyn: 3 total files, 0 altered files'
} elseif ($Package -ceq 'vercmp') {
  $label = 'vercmp 3.5.4-1'
  $listing = "vercmp $base/bin/vercmp"
  $integrity = 'vercmp: 1 total file, 0 altered files'
} elseif ($Package -cin @('pmclient','hello','xdump','urlencode','grepcidr','ddate','minised','hexd','csvquote','qprint','fex','bgrep')) {
  $label = switch ($Package) {
    'hello' { 'hello 2.12.3-1' }
    'xdump' { 'xdump 1.0.0-1' }
    'urlencode' { 'urlencode 1.6.0-1' }
    'ddate' { 'ddate 0.2.2-3' }
    'minised' { 'minised 1.16-2' }
    'hexd' { 'hexd 1.1.0-1' }
    'csvquote' { 'csvquote 0.r52.baf37fa-1' }
    'qprint' { 'qprint 1.1-1' }
    'bgrep' { 'bgrep 1.0-1' }
    'fex' { 'fex 2.0.0-1' }
    'grepcidr' { 'grepcidr 2.0-1' }
    'pmclient' { 'pmclient 3.5.4-1' }
  }
  $listing = "$Package $base/bin/$Package"
  $integrity = "${Package}: 1 total file, 0 altered files"
} else {
  $label = 'xostext 1.0-1'
  $listing = "xostext $base/bin/cat`r`nxostext $base/bin/head"
  $integrity = 'xostext: 2 total files, 0 altered files'
}

function Invoke-XosShell([string]$Command) {
  if ($Command.Length -gt 63) { throw "Shell command too long: $Command" }
  $lines = @($Command | & pwsh -NoProfile -File "$root/scripts/boot.ps1" -Port $Port -Attach)
  if ($LASTEXITCODE -or $lines.Count -lt 4 -or
      $lines[0] -cne 'XilianOS 0.3-dev | Xilian-32 | Tang Nano 20K | 8 MiB SDRAM' -or
      $lines[1] -cne 'Type help for commands. Ctrl+C detaches.' -or $lines[2] -cne $Command) {
    throw 'Expected an idle XilianOS shell.'
  }
  return $lines[3..($lines.Count-1)] -join "`n"
}

function Test-XosShell([string]$Command, [string]$Expected) {
  $reply = Invoke-XosShell $Command
  Write-Output "$Command`n$reply"
  # Compare control bytes such as csvquote's unit separator exactly.
  if (![string]::Equals($reply, $Expected, [StringComparison]::Ordinal)) {
    throw "Expected [$Expected] for $Command"
  }
}

function Test-XosGuest([string]$File, [string]$Words, [string]$Expected) {
  if ((Get-FileHash -LiteralPath $File).Hash -cne $hashes[$File]) {
    throw "Guest changed: $File"
  }
  Write-Output "$([IO.Path]::GetFileName($File)) $Words"
  $reply = & "$root/scripts/run_elf.ps1" -Port $Port -File $File -Arguments $Words
  Write-Output $reply
  if ($reply -isnot [string] -or $reply -cne $Expected) { throw "Expected [$Expected]" }
}

$hashes = @{}
foreach ($file in $pm, $carrier) {
  $hashes[$file] = (Get-FileHash -LiteralPath $file).Hash
  Write-Output "$file SHA256 $($hashes[$file])"
}
if ($batch) {
  & python -B "$PSScriptRoot/aur_repo.py" --check-only
} else {
  & python -B "$PSScriptRoot/makepkg_i386.py" --package $Package --check-only
}
if ($LASTEXITCODE) { throw 'makepkg archive verification failed' }
$view = Invoke-XosShell 'ui status'
if ($view -cnotin @('UI Shell', $homeView)) { throw 'Expected idle shell or HD Files home' }
$created = $installed = $false
try {
  Test-XosShell 'cat /ram/pm.conf' '[options]'
  Test-XosShell "ls $base" 'Not found'
  if ($batch) {
    Test-XosGuest $carrier "init $token" "Repository ready`r`nExit 0"
    $created = $true
    Test-XosGuest $pm "-Sl -r $base" "$listing`r`nExit 0"
    $reply = ($labels | ForEach-Object { "installed $_" }) -join "`r`n"
    Test-XosGuest $pm "-Sr$base --noconfirm $names" "$reply`r`nExit 0"
    $installed = $true
    Test-XosGuest $pm "-Qkk -r $base" "$integrity`r`nExit 0"
  } else {
    Test-XosGuest $carrier "init $token" "Archive ready`r`nExit 0"
    $created = $true
    Test-XosGuest $pm "-U --noconfirm -r $base $base/a" "installed $label`r`nExit 0"
    $installed = $true
    Test-XosGuest $pm "-Q -r $base" "$label`r`nExit 0"
    Test-XosGuest $pm "-Ql -r $base $Package" "$listing`r`nExit 0"
    Test-XosGuest $pm "-Qkk -r $base $Package" "$integrity`r`nExit 0"
  }
  Test-XosGuest $carrier "check $token" "Payload verified`r`nExit 0"
  if ($Package -ceq 'vercmp') {
    Test-XosShell "linux $base/bin/vercmp 1.9-1 1.10-1" "-1`nExit 0"
    Test-XosShell "linux $base/bin/vercmp 3.5.4 3.5.4-1" "0`nExit 0"
    Test-XosShell "linux $base/bin/vercmp 1:1.0-1 9.9-9" "1`nExit 0"
  } elseif ($Package -ceq 'pmclient') {
    Test-XosShell "linux $base/bin/pmclient -Q pacman" "pacman 3.5.4-1`nExit 0"
  } elseif ($Package -ceq 'xosdyn') {
    Test-XosShell "linux $base/bin/ld-xos $base/bin/dyn 7" "dynamic 42`nExit 0"
    Test-XosShell "linux $base/bin/ld-xos $base/bin/dyn 4" "dynamic 39`nExit 0"
    Test-XosShell "linux $base/bin/ld-xos $base/bin/dyn x" "Exit 2"
  } elseif ($Package -ceq 'bgrep') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i XOS-XOS" 'OK'
    try {
      Test-XosShell "linux $base/bin/bgrep -c 584f53 $base/i" "2`nExit 0"
      Test-XosShell "linux $base/bin/bgrep -b 58??53 $base/i" "00000000`n00000004`nExit 0"
      Test-XosShell "linux $base/bin/bgrep -c 00 $base/i" "0`nExit 1"
    } finally {
      Test-XosShell "cat $base/i" 'XOS-XOS'
      Test-XosShell "rm $base/i" 'OK'
      Test-XosShell "ls $base/i" 'Not found'
    }
  } elseif ($Package -ceq 'fex') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i red:green:blue" 'OK'
    try {
      Test-XosShell "linux $base/bin/fex -f $base/i :2" "green`nExit 0"
      Test-XosShell "linux $base/bin/fex -f $base/i :{1,-1}" "red:blue`nExit 0"
    } finally {
      Test-XosShell "cat $base/i" 'red:green:blue'
      Test-XosShell "rm $base/i" 'OK'
      Test-XosShell "ls $base/i" 'Not found'
    }
  } elseif ($Package -ceq 'qprint') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i X=69lian=21" 'OK'
    try {
      Test-XosShell "linux $base/bin/qprint -d $base/i" "Xilian!`nExit 0"
      Test-XosShell "linux $base/bin/qprint -e $base/i" "X=3D69lian=3D21=`nExit 0"
    } finally {
      Test-XosShell "cat $base/i" 'X=69lian=21'
      Test-XosShell "rm $base/i" 'OK'
      Test-XosShell "ls $base/i" 'Not found'
    }
  } elseif ($Package -ceq 'csvquote') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i 1,Qa,bQ" 'OK'
    try {
      Test-XosShell "linux $base/bin/csvquote -q Q $base/i" "1,Qa$([char]0x1f)bQ`nExit 0"
    } finally {
      Test-XosShell "cat $base/i" '1,Qa,bQ'
      Test-XosShell "rm $base/i" 'OK'
      Test-XosShell "ls $base/i" 'Not found'
    }
  } elseif ($Package -ceq 'hexd') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i XOS!" 'OK'
    try {
      Test-XosShell "linux $base/bin/hexd -p -w4 $base/i" "    0000  58 4f 53 21  XOS!`nExit 0"
    } finally {
      Test-XosShell "cat $base/i" 'XOS!'
      Test-XosShell "rm $base/i" 'OK'
    }
  } elseif ($Package -ceq 'minised') {
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i red-red" 'OK'
    try {
      Test-XosShell "linux $base/bin/minised s/red/blue/g $base/i" "blue-blue`nExit 0"
      Test-XosShell "linux $base/bin/minised s/red/blue/ $base/i" "blue-red`nExit 0"
    } finally {
      Test-XosShell "cat $base/i" 'red-red'
      Test-XosShell "rm $base/i" 'OK'
    }
  } elseif ($Package -ceq 'ddate') {
    Test-XosShell "linux $base/bin/ddate 1 1 2026" "Sweetmorn, Chaos 1, 3192 YOLD`nExit 0"
    Test-XosShell "linux $base/bin/ddate 29 2 2024" "St. Tib's Day, 3190 YOLD`nExit 0"
    Test-XosShell "linux $base/bin/ddate 29 2 2023" "Invalid date -- out of range`nExit 255"
  } elseif ($Package -ceq 'grepcidr') {
    # A local documentation address in this invocation's fresh private root.
    Test-XosShell "ls $base/i" 'Not found'
    Test-XosShell "write $base/i 192.0.2.7" 'OK'
    try {
      Test-XosShell "linux $base/bin/grepcidr -c 192.0.2.7 $base/i" "1`nExit 0"
      Test-XosShell "linux $base/bin/grepcidr -c 192.0.2.8 $base/i" "0`nExit 1"
    } finally {
      Test-XosShell "cat $base/i" '192.0.2.7'
      Test-XosShell "rm $base/i" 'OK'
    }
  } elseif ($Package -ceq 'urlencode') {
    Test-XosShell "linux $base/bin/urlencode -f /ram/pm.conf" "%5boptions%5d%0a`nExit 0"
  } elseif ($batch -or $Package -ceq 'xdump') {
    if ($batch) {
      Test-XosShell "linux $base/bin/hello -g XilianOS" "XilianOS`nExit 0"
      Test-XosShell "linux $base/bin/urlencode -f /ram/pm.conf" "%5boptions%5d%0a`nExit 0"
    }
    $dump = "00000000  5b 6f  70 74  |[opt|`n00000004  69 6f  6e 73  |ions|`n" +
            "00000008  5d 0a         |].|`n0000000a`nExit 0"
    Test-XosShell "linux $base/bin/xdump -w 4 /ram/pm.conf" $dump
  } elseif ($Package -ceq 'hello') {
    Test-XosShell "linux $base/bin/hello" "Hello, world!`nExit 0"
    Test-XosShell "linux $base/bin/hello -t" "hello, world`nExit 0"
    Test-XosShell "linux $base/bin/hello -g XilianOS" "XilianOS`nExit 0"
    Test-XosShell "linux $base/bin/hello --greeting=Tang" "Tang`nExit 0"
  } else {
    Test-XosGuest $pm "-Qo -r $base $base/bin/head" "$base/bin/head is owned by $label`r`nExit 0"
    Test-XosShell "linux $base/bin/cat /ram/pm.conf /ram/pm.conf" "[options]`n[options]`nExit 0"
    Test-XosShell "linux $base/bin/cat $base/z /ram/pm.conf" "cat: $base/z: cannot stat file`n[options]`nExit 1"
    Test-XosShell "linux $base/bin/head -n 1 /ram/pm.conf" "[options]`nExit 0"
    Test-XosShell "linux $base/bin/head -n 0 /ram/pm.conf" "Exit 0"
    Test-XosShell "linux $base/bin/head -n 1 $base/bin" "head: regular file required`nExit 1"
  }
} finally {
  try {
    # Only remove positively acknowledged installations and unchanged payloads.
    if ($installed) {
      Test-XosGuest $carrier "check $token" "Payload verified`r`nExit 0"
      if ($batch) {
        $reply = ($labels | ForEach-Object { "removed $_" }) -join "`r`n"
        Test-XosGuest $pm "-Rr$base --noconfirm $names" "$reply`r`nExit 0"
      } else {
        Test-XosGuest $pm "-R --noconfirm -r $base $Package" "removed $label`r`nExit 0"
        Test-XosGuest $pm "-Q -r $base $Package" "error: package `"$Package`" not found`r`nExit 1"
      }
    }
    if ($created) {
      Test-XosShell "ls $base/bin" '(empty)'
      Test-XosShell "ls $base/db/local" '(empty)'
      Test-XosShell "ls $base/db/db.lck" 'Not found'
      $removed = if ($batch) { 'Repository removed' } else { 'Fixture removed' }
      Test-XosGuest $carrier "clean $token" "$removed`r`nExit 0"
      Test-XosShell "ls $base" 'Not found'
    }
  } finally {
    if ($view -ceq $homeView) { Test-XosShell 'gui' $homeView }
    Test-XosShell 'ui status' $view
  }
}
Write-Output 'XILIANOS LIVE MAKEPKG I386 PASS'
