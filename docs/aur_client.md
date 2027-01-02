# Native AUR source cache

The i386 [xaur program](../ports/aur/client/client.c) reads a local source
repository in XilianOS RAMFS. It lists packages, reports metadata, plans
transitive dependencies and extracts sources in dependency order. Use
[`xaur -S BASE`](aur_sync.md) to request missing sources from a pinned LAN
mirror, compile them with [guest TinyCC](aur_tinycc.md), build the
[package](aur_guest.md) and install it with pacman. A trusted host handles
AUR Git and Internet HTTPS. The client never interprets PKGBUILD.

## Prepare a source cache

Use trusted inputs only. XilianOS shares application and kernel privileges.
With the [xos-cc prerequisites](compiler.md) available, cache the pinned
tinf release once. To prepare source without compiling the upstream program,
use `--fetch`. The host reads an AUR Git revision and verifies strong source
checksums. Add `--snapshot DIR` for a trusted Git clone or offline directory.
This path shares the [mirror input restrictions](aur_network.md).

```powershell
python -B scripts/prepare_tinf.py
python -B ports/aur/client/build.py --fetch rot13
```

Alternatively, with `$out` set to the result directory from a previous
`python -B scripts/xaur.py --auto rot13` build, use the manifest mode.

```powershell
python -B ports/aur/client/build.py --stage "$out"
```

The build prints a fresh directory under `build/obj_xaur_*`. Set `$tools`
to that directory. It contains the standalone `xaur.elf` and a `stage.elf`
which puts the executable at `/ram/xaur` and creates `/ram/aur`. Omit both
`--stage` and `--fetch` to use a [network mirror](aur_network.md) or another separately
populated cache. To bundle more packages, pass
multiple output directories after `--stage`. Include each base only once.
Dependency snapshots in `inputs/deps` are collected automatically.

In manifest mode the host verifies the manifest hashes of the inputs it reads and replays
the automatic builder's source checks, including applicable pins. It
repackages the selected project files, preserving their bytes. A modified
manifest is not an independent trust anchor. Review the source, origin and
licenses before use. The carrier limits the combined payload to 384 KiB.

## Use the guest

With an idle full XilianOS kernel, a fresh workspace and the serial console
closed, substitute the correct port. Wait for `Staged /ram/xaur and /ram/aur`
and `Exit 0` before attaching.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$tools/stage.elf"
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

```text
linux /ram/xaur list
linux /ram/xaur info rot13
linux /ram/xaur resolve rot13
linux /ram/xaur extract rot13
ls /ram/src/rot13
```

For rot13 3-3, expect `rot13.c`. Resolution reads metadata alone. Extraction
also checks each archive. Each output package directory must be new.
Files are created exclusively and read back. On error the client attempts
to remove only the entries created in that invocation, including earlier
dependencies. Check any reported incomplete paths. RAMFS is volatile and
its shared 64 nodes include directories. No SD or Flash writes are involved.

## Cache contract

* One `/ram/aur/BASE/.SRCINFO` and `/ram/aur/BASE/src.tar.gz` per base.
  The ASCII metadata fits 8 KiB. A single `pkgname` equals `pkgbase`,
  with a lowercase package name of up to 23 characters, one `pkgver`,
  one decimal `pkgrel` and one description of up to 127 bytes. The complete
  version fits 23 bytes. Split packages and unknown fields are rejected.
* Up to 12 packages, 6 active recursion levels and 12 dependency edges
  per package. `--stage`, `--fetch` and `--sync` count each `depends` line
  separately, even if several constraints reference the same package.
  Only the unversioned `glibc` and `gcc-libs` markers take no slots.
  The planner checks every edge, including shared dependencies,
  and rejects missing entries, cycles and version conflicts. It supports
  exact `=` string matches and `<`, `<=`, `>`, `>=` for dotted numeric
  versions. A release is compared only if requested. The host checks
  constraints from `.SRCINFO` before reading that package's source files.
  For example, `libx>=2.10-1` and `libx=2.1rc1` are supported. The client
  cannot order versions such as `2.1rc1`, so `libx>=2.1rc1` is rejected.
  There is no full Arch version comparison, virtual provider lookup or
  installed DB lookup.
* Unversioned `glibc` and `gcc-libs` are static runtime markers. The
  `makedepends` declarations `gcc`, `make`, `cmake`, `autoconf` and
  `automake` are host build hints. These markers do not install any tools.
* [Source archive helper](../ports/aur/client/aur_source.py) emits one
  gzip member up to 96 KiB, inflating to at most 256 KiB of POSIX ustar.
  That limit includes a 512-byte header per file, each file rounded up to
  512 bytes and two zero end blocks. A single file can occupy up to 260,608
  bytes if it compresses enough. The helper drops optional trailing record
  padding only when needed, keeping existing mirror hashes stable.
  The guest accepts up to 24 regular files and directories in total,
  requiring at least one file. Relative paths fit 80 ASCII bytes with
  components of 1-63 letters, digits or `+_.-`. Dot and parent components,
  absolute paths, links, duplicate names, extended headers and nonzero
  padding are rejected. The guest checks gzip CRC and tar checksums.
  Authentication and original source digests must be handled before staging.
* Output lives in `/ram/src/BASE/`. The archive stores the selected project
  tree, so its gzip bytes are independent of upstream source archive hashes.

## Regression

With the full kernel built, tinf cached and Unicorn available, run the
[guest regression](../tests/aur_client_i386.py). The optional second command
also checks the actual guest write against the original rot13 source bytes.

```powershell
python -B tests/aur_client_i386.py
python -B tests/aur_client_i386.py --rot13 "$out"
```

The fixtures cover shared and transitive dependencies, incompatible versions,
missing packages, cycles, invalid paths, a link, corrupt gzip, oversized
output, rollback, re-staging and repeat extraction. These tests run under
emulation without connecting to hardware.
