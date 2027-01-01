# Install a C package with xaur -S

Run `xaur -S rot13` in the XilianOS shell to build and install from source.
The [i386 client](../ports/aur/client/client.c) can use a local source
cache or download missing packages from a pinned LAN mirror. The guest
does the dependency walk, extraction, compilation, static linking,
packaging, installation and verification. A host still prepares the
compiler and source pins, reads AUR Git and fetches upstream HTTPS.

Use reviewed sources only. XilianOS has a shared address space and the
guest has no sandbox. The loader, compiler and installed programs share
kernel privileges. The mirror is for public data on a trusted LAN. A
digest establishes that the response matches the selected snapshot.
It cannot establish that the source is trustworthy.

## Bootstrap or restore

On the full Tang kernel a [saved environment](xenv.md) restores the toolchain,
cache, pacman and its package database together. Use `xenv load 0001` on
a fresh session for slot 0001. Skip staging when loading a snapshot.
Use the following bootstrap for initial setup or to start over.

Build the full kernel from this checkout using the [project instructions](../README.md).
It needs the Linux i386 ABI with fork, execve, wait and static GS TLS. See the
[TinyCC prerequisites](aur_tinycc.md) and [pacman build](pacman.md).
From the XilianOS checkout, prepare the reusable tools.

```powershell
python -B scripts/prepare_tinf.py
python -B ports/aur/tinycc/build.py
python -B scripts/build_pacman.py
pwsh -NoProfile -File scripts/stage_pacman.ps1 -BuildOnly
```

Choose one of the following client builds. The last line prints the new
client directory. Set `$client` to that directory.

### Local sources

```powershell
python -B ports/aur/client/build.py --fetch rot13
```

This courier contains the client, metadata and compressed sources.
Append `--snapshot PATH` to use a trusted local AUR clone or snapshot.
For a local dependency graph, [manifest mode](aur_client.md) stages the
source inputs of a previous host build. No prebuilt application is staged.

### On-demand downloads

```powershell
python -B ports/aur/client/build.py --sync rot13 --host 192.168.1.8 --port 8080
```

Use the mirror host's actual private IPv4 address. Pass more root names
after `--sync` to prepare several packages. The builder traverses AUR
source dependencies automatically. With `--repo PATH` it works offline,
reading each base from `PATH/BASE` including its own `.SRCINFO` and
source files. The host parses supported declarative build inputs,
including selected Make, Automake, Autoconf and CMake targets.
It never runs upstream PKGBUILD, configure scripts or shell recipes.

`--sync` checks every requested executable name before fetching sources.
The guest reserves `xaur` and `pacman` as installation targets. A source
dependency named `xaur` can still be linked into another executable.

Before writing source pins, `--sync` checks each requested executable
and its dependencies against the guest linker's 14 C unit limit.
Shared dependencies count once per executable. Header-only packages
and unused C files take no link slots. Separate executables have
independent limits.

Each explicit include directory must contain a file in the selected
source archive, directly or in a subdirectory. Paths are case-sensitive.
For example, `vendor/api/x.h` supplies both `-Ivendor` and `-Ivendor/api`.
A directory containing only discarded files such as a README will be
absent after extraction. The builder rejects that path before writing
pins. It keeps the first occurrence of each include directory to preserve
the compiler's search order.

The builder also checks the guest's 16 compiler argument slots. The
driver reserves four, leaving twelve for include paths and definitions.
Each package sees its own include paths and those of its transitive
dependencies. Each package root takes one path. Shared dependencies
count once, and only the current package's definitions count, including
`HAVE_CONFIG_H=1` for generated headers. A command-line macro name can
use up to 63 ASCII bytes. The full `NAME` or `NAME=VALUE` field can use
up to 80 bytes, excluding the `-D` prefix. The manifest records local
counts in `include_count` and `define_count`.

Each `xaur -S` invocation can collect up to eight distinct `license` values
across the requested package and its transitive dependencies. The host
checks each root separately before writing any pins. Like the client, it
trims surrounding whitespace and compares values case-sensitively. This
check leaves the original `.SRCINFO` bytes intact.

Before publishing any pins, `--sync` also rejects a dependency graph
that needs more than 64 RAMFS nodes at link time. It counts the root,
compiler, runtime object, pacman, source caches, extracted files and
directories, build workspace and output ELF. Only a single package
with one C unit skips intermediate object files. Shared dependencies
and parent directories count once per executable.

RAMFS also has 160 data blocks of 4 KiB each. Each pin's `source_blocks`
counts the cached `.SRCINFO`, `src.tar.gz` and extracted files, including
generated build plans and headers. Each file rounds up independently.
Empty files and directories use nodes but no data blocks. The builder
sums these counts once per dependency and reserves at least one block
each for `xtcc`, `xlib.o`, `pacman`, the output ELF and each object file.
It rejects any graph whose minimum exceeds capacity before writing pins.
Both checks are lower bounds. Actual binaries, the client, other cached
files and package installation can require additional space.

Review each `pins/BASE/manifest.json`, its upstream sources, licenses and
the selected C files listed in `units`. The courier contains an endpoint
and digest table. Only the HTTP server needs the payload files. Serve the generated
`public` directory in another terminal and stop the server after use.

```powershell
python -m http.server 8080 --bind 192.168.1.8 --directory "$client/public"
```

The [COM2 transport](aur_network.md) needs an ESP-AT module already
associated with the network in single-connection mode. Verify
`wifi probe` and `wifi status` before a hardware attempt. The server
can be a separate LAN machine. A new endpoint or snapshot needs a new
client. To reuse individually prepared mirrors use `--mirrors DIR ...`.

### Stage and install

With an idle kernel and closed serial console, replace COM4 with the
actual loader port. For each upload check `Exit 0` before continuing.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/tinycc/stage.elf
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pacman_bootstrap.elf
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$client/stage.elf"
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

At the guest prompt run the following commands. The example uses
rot13 3-3. The first command ends with the pacman file check and
`Exit 0`. The program prints `KvyvnaBF`. The last command uninstalls it.

```text
xaur -S rot13
linux /ram/bin/rot13 XilianOS
pacman -R --noconfirm rot13
```

The shell resolves `xaur` to the staged `/ram/xaur`. The equivalent
explicit invocation is `linux /ram/xaur -S rot13`. A missing compiler or
pacman stops the command before network access. The source cache,
installed files and pacman database live in RAMFS. Use an explicit
`xenv save NNNN` to keep a point-in-time copy.

## Build and failure behavior

* The guest checks the [source graph](aur_client.md) independently.
  It fetches a pinned package on a cache miss and checks both lengths
  and SHA-256 on reuse. Local unpinned snapshots are explicitly trusted.
  Already verified downloads survive a later failure. An invalid existing
  entry blocks installation and is left intact for inspection.
* The [build driver](../ports/aur/client/sync.c) reads a bounded
  `.xaur-plan` for projects with multiple units, flags or custom paths.
  A simple `BASE.c` needs no plan. Only relative C paths, include
  directories, restricted defines and declared library names are
  accepted. Compiles run with separate definitions and headers scoped
  to the package and its dependencies. Libraries are statically linked
  into the root program. Only the root is installed. Combined source
  licenses are retained in package metadata.
* Each child runs through fork, execve and wait. A single-source root
  uses one [TinyCC](aur_compact.md) invocation. Multiple units use
  relocatable objects followed by one link. The embedded
  [packager](aur_guest.md) validates the resulting ELF and produces a
  ustar archive. The guest runs `pacman -U --noconfirm` followed by
  `pacman -Qkk BASE`. Existing installation targets are refused.
* Keep `/ram/xprogram`, `/ram/local.pkg.tar`, `/ram/.xaur-build` and the
  relevant `/ram/src/BASE` paths free. The client cleans up its own
  intermediate files. Existing extracted trees are protected. Do not
  run a manual extract before syncing the same package. After a failed
  post-install check, inspect the installed package with pacman. No
  removal or automatic rollback of an installed package is attempted.
* The graph is limited to 12 bases, 6 levels and 12 edges per base.
  Other limits include 14 C units in total, 16 include paths, 16 argv
  entries per invocation, 8 distinct source licenses and a 96 KiB final
  executable with a 256 KiB load window. The whole working set must fit
  the 640 KiB, 64-node RAMFS. The [SDK](aur_sdk.md) targets integer C
  and selected POSIX calls. Split packages, arbitrary AUR scripts,
  dynamic libraries and a complete Arch build environment are outside
  this profile. Test each program on its intended CPU.

## Verification

Run the guest regressions with Python and Unicorn. The default test
generates its own dependency fixtures. Use a local rot13 3-3 client
courier for `--client`. The [RTL and PC setup](aur_tinycc.md) also
applies to the second and third backends.

```powershell
python -B tests/aur_sync_i386.py
python -B tests/aur_sync_i386.py --client "$client/stage.elf"
python -B tests/aur_sync_i386.py --client "$client/stage.elf" --rtl
```

```sh
python3 -B tests/aur_sync_i386.py --client "$client/stage.elf" --iso build/pc/XilianOS.iso
```

The optional corpus test takes reviewed host `--auto` output directories
as in the [SDK tests](aur_sdk.md). It reads only the source snapshots in
`inputs`, builds one network client and boots a fresh guest for each
package. Each guest makes a real HTTP request over a simulated ESP-AT
serial interface backed by a loopback server. The test checks the exact
output through installation, program execution and removal.

```powershell
python -B tests/aur_sync_i386.py --sources "$hexd" "$xdump" "$rot13" "$ddate" "$minised" "$qprint" "$urlencode"
```

| Environment | Observed result |
| --- | --- |
| Host bootstrap | 199168-byte xtcc, 221336-byte SDK courier, 42737 instructions checked in the compiler |
| Unicorn with HTTP loopback | hexd 1.1.0-1, xdump 1.0.0-1, rot13 3-3, ddate 0.2.2-3, minised 1.16-2, qprint 1.1-1 and urlencode 1.6.0-1 installed, ran and were removed |
| Unicorn dependency fixtures | Shared transitive dependency fetched once, cached reinstall, separate compile definitions, scoped sibling headers, header-only dependencies, result 42 |
| Failure fixtures | Missing pin, digest mismatch, modified cache, occupied path, compiler failure and repeated installation rejected |
| GRUB/QEMU and compact RTL | Local rot13 build, install, file check, duplicate rejection, execution and removal |

The online preparation test read AUR Git revision
`874ff4b454b055c456c761ade3c6bda01f449667` for rot13 and passed the
loopback install test. Verilator ran the [compact CPU](https://github.com/linbufan-create/xilian32/tree/ace86f49167e843fd26f74e86791451d58690b68)
with GS TLS and register bit operations. Its local rot13 run took
797285346 simulated clocks including UART transfers. These results
do not measure physical FPGA performance or test an actual ESP32-C3.
