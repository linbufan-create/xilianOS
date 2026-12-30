# Automatic AUR compatibility checks

[aur_batch.py](../scripts/aur_batch.py) runs each trusted package in its
own build directory, using two workers by default. Use `--jobs 1` to
serialize or up to four workers. With `--guest`, each successful build
also gets a fresh XilianOS session in Unicorn. The runner preserves a
log for every input and writes `report.json` under the printed directory.
A failed build or guest test gives a nonzero batch exit status, including
when other packages passed.

```powershell
python -B scripts/aur_batch.py rot13 hexd
python -B scripts/aur_batch.py --guest rot13=path/to/rot13 hexd=path/to/hexd
```

Bare names fetch current sources. `BASE=DIR` selects a local snapshot.
`--cache` resolves bare names to existing reviewed caches, with no
downloads. `--dep-root DIR` supplies trusted local library sources.
Read the [automatic build limitations](aur.md#automatic-c-packages).
The batch runner never calls the per-package reviewed builders.

| Status | Evidence |
| --- | --- |
| built | Static link, ELF checks, package and UART carrier completed |
| installed | The guest installed, checked and removed the package. No execution probe is defined |
| executed | The guest also ran the program and matched its expected output |
| build-failed | Source, build or packaging stage failed |
| guest-failed | An artifact was produced but the requested guest check failed |

## Sample run

The sample below uses the eleven existing catalog caches plus a local
rot13 AUR Git snapshot at `874ff4b454b055c456c761ade3c6bda01f449667`.
Set `$rot13` to that checkout. For the guest tests prepare the full
kernel, [pacman bootstrap](pacman.md) and the [pipeline tool](pipes.md).
Use a Python environment with Unicorn. No serial device is used.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source apps/tools/pipeline.c -Output build/PIPELINE.ELF
python -B scripts/aur_batch.py --cache --guest "rot13=$rot13" hexd xdump bgrep csvquote-git ddate fex grepcidr hello minised qprint urlencode
```

Five of these twelve snapshots passed the functional checks. Two separate
runs produced identical manifests and artifact digests for the five.
This small sample is specific to this checkout and does not estimate the
compatibility of the AUR as a whole.

| Snapshot | Build input | Observed in XilianOS under Unicorn |
| --- | --- | --- |
| rot13 3-3 | C file | Transformed XilianOS and reversed the transformation |
| hexd 1.1.0-1 | Make implicit target | Printed hexadecimal and ASCII columns for a four-byte file |
| xdump 1.0.0-1 | makefile | Printed grouped bytes and final offset for the same input |
| minised 1.16-2 | Make object prerequisites | Replaced first and all matches, leaving the input unchanged |
| urlencode 1.6.0-1 | Automake and configure.ac | Encoded the output of guest pacman through a real pipe |

The rot13 build emits a signed comparison warning. The minised build
reports a signed comparison and a potentially uninitialized upstream
variable. Use small trusted test inputs. These are functional probes,
not full upstream test suites or a safety review.

| Remaining snapshot | First blocking condition in automatic mode |
| --- | --- |
| bgrep | Unsupported checkdepends metadata |
| csvquote-git | VCS, conflicts and provides metadata outside this subset |
| ddate | Custom CMake command |
| fex | Symbolic link in the source archive |
| grepcidr | Missing memory.h |
| hello | Source selection limit |
| qprint | Missing project-specific config.h |

These failures refer to the automatic path. The eleven [reviewed
ports](aur.md) remain separate. No failed package is silently replaced.

## Additional evidence

The [dependency fixture](../tests/aur_projects.py) uses a CMake executable
and two static source libraries selected by Make and Automake. It checks
diamond dependencies, version checks, include and macro isolation,
ignored extra entry points, checksum failures and cycles. Offline replay
produced the same ELF and the installed program printed `resolved 42`.
Online dependency fetch tests substitute local snapshots for the network.

The compact RTL tests used Xilian-32
`ace86f49167e843fd26f74e86791451d58690b68`. Set each variable below to
the corresponding automatic output directory. `$depcheck` comes from
`tests/aur_projects.py --guest`. Prepare the PIE and device
[fixtures](uart_elf.md) first.

```powershell
python -B tests/compact_uart.py --auto-tools "$hexd" "$xdump" "$minised" "$depcheck"
python -B tests/aur_guest_i386.py "$out" --rtl
```

The compact CPU executed hexd, xdump, minised and depcheck over simulated
UART. For rot13 the [guest packager](aur_guest.md) built an archive from
metadata and the compiled ELF, then guest pacman installed, verified and
removed it. The program ran between verification and removal. The
Unicorn test separately compared the entire 10,240-byte archive against
the host reference. No physical board was used.
