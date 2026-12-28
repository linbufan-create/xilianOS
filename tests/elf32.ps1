# Run byte-layout and rejection checks with host GCC.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& "$root/scripts/demo.ps1"
$exe = "$root/build/test_elf32.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror "$root/tests/elf32.c" "$root/kernel/elf32.c" "$root/kernel/linux_stack.c" -o $exe
if ($LASTEXITCODE) { throw 'Host compile failed' }
& $exe
if ($LASTEXITCODE) { throw 'Host checks failed' }
$pc = "$root/build/test_elf32_pc.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror -DXOS_PC=1 "$root/tests/elf32.c" "$root/kernel/elf32.c" "$root/kernel/linux_stack.c" -o $pc
if ($LASTEXITCODE) { throw 'PC host compile failed' }
& $pc
if ($LASTEXITCODE) { throw 'PC host checks failed' }
$c2 = "$root/build/test_elf32_c2.exe"
& gcc -std=c11 -O2 -Wall -Wextra -Werror -DXOS_NO_PIE_REL "$root/tests/elf32.c" "$root/kernel/elf32.c" "$root/kernel/linux_stack.c" -o $c2
if ($LASTEXITCODE) { throw 'C2 host compile failed' }
& $c2
if ($LASTEXITCODE) { throw 'C2 host checks failed' }
