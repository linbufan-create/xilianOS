# Build a pacman archive in XilianOS

The [native xmakepkg program](../ports/aur/guest/xmakepkg.c) runs on the
XilianOS Linux i386 ABI. It reads two files in RAMFS, constructs the package
metadata and writes a POSIX ustar archive for [guest pacman](pacman.md).
The [native sync client](aur_sync.md) also calls this packager directly
with metadata from its dependency graph. For the workflow below the host
compiles the executable. To build it inside
XilianOS, use the [TinyCC example](aur_tinycc.md) with the
[local source client](aur_client.md). Neither path executes PKGBUILD.

## Prepare two inputs

Use only trusted inputs. XilianOS programs share memory and privileges
with the kernel. The host scripts use the [xos-cc toolchain](compiler.md).
For an [automatic build](aur.md#automatic-c-packages), set `$out` to the
directory printed by `python -B scripts/xaur.py --auto rot13`, then run

```powershell
python -B ports/aur/guest/stage.py "$out"
```

This mode verifies the manifest hashes for `inputs/.SRCINFO` and
`rot13.elf`. It ignores the host archive and its carrier. Alternatively
supply a trusted metadata file and a matching xos-cc executable directly.
The following mode needs neither a host archive nor a manifest. Check the
origin and integrity of the pair yourself before using it.

```powershell
python -B ports/aur/guest/stage.py --raw "$out/inputs/.SRCINFO" "$out/rot13.elf"
```

Both modes audit the ELF on the host and print a new directory under
`build/obj_aur_guest_*`. Set `$tools` to that directory.

## Package and install

On an idle full kernel with [pacman staged](pacman.md), close the console and
substitute the correct serial port. Use a fresh RAMFS workspace with no
`/ram/xsrcinfo`, `/ram/xprogram` or `/ram/local.pkg.tar`. The first upload
writes the raw metadata and executable. Continue only after
`Staged /ram/xsrcinfo and /ram/xprogram` and `Exit 0`.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$tools/inputs.elf"
```

The second ELF is a reusable packager. It reads the two files, validates
the executable with the [kernel ELF loader](../kernel/elf32.c) in a private
scratch arena without calling its entry point, and builds the archive.
The inputs and archive use exclusive creation and readback verification.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$tools/xmakepkg.elf"
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

For rot13 3-3 expect `Built rot13 3-3 in /ram/local.pkg.tar` and `Exit 0`.
Inspect the package before installing it in the guest shell.

```text
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Qkk rot13
linux /ram/bin/rot13 XilianOS
```

Expected text is `KvyvnaBF` followed by a space and newline. To undo this
example, use `pacman -R --noconfirm rot13` and remove only the three files
created by this run. The workspace is volatile. No SD or flash writes
are involved.

## Format and limits

* One package whose name equals its base, containing one `bin/NAME`
  executable. The version is an alphanumeric token with optional
  `_ . +` punctuation and a decimal release. Name and complete version each
  fit 23 bytes. The description fits 127 bytes.
* Up to 8 KiB of ASCII .SRCINFO, including one to eight license identifiers.
  Name, version, release, description and license fields are required.
  The archive records GPL3 for the linked runtime and upstream licenses.
  The guest accepts optional unversioned `glibc` and `gcc-libs` markers for
  static programs. It rejects other dependencies and unknown directives,
  including build dependencies. Source digests are the host's responsibility.
* Up to 96 KiB of ELF input. Loaded segments must fit the first 256 KiB of
  the XilianOS application range. The loader checks layout, not behavior.
  Allow RAMFS space for the original inputs, the archive and the installation.
  Files outside the declared inputs, scripts and extra data are unsupported.

## Regression

Build the full kernel and pacman bootstrap first. With Unicorn available,
the [regression](../tests/aur_guest_i386.py) compares the guest archive
write byte-for-byte with the host reference for rot13 3-3. It exercises the
guest pacman transaction, program output and removal, malformed metadata,
bad ELF input and existing files. The optional second invocation also
replays the positive path in the [compact RTL harness](../tests/compact_uart.py)
with a sibling `x86_cpu_from_scratch` checkout and MSYS2 Verilator.
Neither invocation connects to a physical board.

```powershell
python -B tests/aur_guest_i386.py "$out"
python -B tests/aur_guest_i386.py "$out" --rtl
```
