# Native TinyCC headers and application runtime

The [TinyCC bootstrap](aur_tinycc.md) makes a two-file SDK for the full
XilianOS Linux i386 environment. The [stager](../ports/aur/tinycc/stage.c)
creates `/ram/xtcc` with mode 0755 and `/ram/xlib.o`. It checks file contents
and compiler permissions, refuses existing paths and rolls back files created
by a failed invocation. Use a fresh RAMFS workspace. The full Tang
kernel can [save and restore the SDK](xenv.md) with the rest of the
development environment.

## How it fits

* The [header generator](../ports/aur/tinycc/sdk.py) combines the pinned
  TinyCC `stddef.h` and `stdarg.h`, fixed-width i386 definitions, the base
  libc, the Linux file ABI and the automatic AUR profile. It resolves
  header overlays at build time and embeds 21 headers in the compiler.
  TinyCC reads the virtual `/ram/inc` files from memory. No directory or
  file descriptors are needed for the SDK headers. Project-specific
  headers and sources still consume normal RAMFS resources.
* The [runtime build](../ports/aur/tinycc/build.py) compiles the shared
  libc, AUR extensions and [POSIX wrappers](aur_posix.md), lowers selected
  i386 instructions and links one relocatable object. The startup adapter
  initializes `environ` and passes `argc`, `argv` and `envp` to the user
  entry point. The build rejects any unresolved symbol other than `main`.
  This object is linked once per executable. The compiler's own C library
  is separate.
* The SDK provides a subset of C and POSIX. The supplied declarations
  cover integer formatting and parsing, file and directory operations,
  stream pushback, time32, private mappings and descriptor operations.
  TinyCC does not supply Clang's destination size builtin. Prefer
  `snprintf` with an explicit capacity. With `sprintf` the caller is
  responsible for sufficient space. Some 64-bit arithmetic can still
  require compiler helpers outside the SDK.

## Try one source tree

Build and stage the [compiler](aur_tinycc.md) and a fresh
[client](aur_client.md) containing a trusted hexd snapshot. In the guest
shell run the following commands with unused output paths.

```text
linux /ram/xaur extract hexd
cd /ram/src/hexd
linux /ram/xtcc /ram/out hexd.c
write /ram/test XOS!
linux /ram/out -p -w 4 /ram/test
```

The dump contains `58 4f 53 21` and `XOS!`. Compiling from the source
directory keeps multi-file commands within the shell's line limit.
Use trusted programs only. The guest has no process-level memory protection.

## Regression

Build the full kernel, cache tinf, build the SDK and make Unicorn available.
The [test runner](../tests/aur_sdk.py) stages a conflicting runtime file
first, checks that it survives, then stages the SDK successfully. It loads
a [C probe](../tests/aur_sdk.c) as source through the guest cache and
compiles and executes it. The probe tests environment setup, numeric
conversion, UTC conversion, file modes, directory traversal, streams,
positioned reads, descriptor duplication, mapping resize and error codes.

```powershell
python -B tests/aur_sdk.py
```

For more coverage use trusted [automatic build outputs](aur.md)
as inputs. Only their checked sources and project metadata are sent for
these programs. Set each variable below to its corresponding output
directory. Any subset can be passed. Testing urlencode also needs
`build/PIPELINE.ELF` from the full build.

```powershell
python -B tests/aur_sdk.py "$hexd" "$xdump" "$rot13" "$ddate" "$minised" "$qprint" "$urlencode"
```

| Snapshot | Guest compile inputs | Behavior checked |
| --- | --- | --- |
| hexd 1.1.0-1 | `hexd.c` | Hex dump with four columns |
| xdump 1.0.0-1 | `xdump.c` | Hex dump including final offset |
| rot13 3-3 | `rot13.c` | Argument conversion |
| ddate 0.2.2-3 | `ddate.c` | Calendar output for 1 January 2026 |
| minised 1.16-2 | `sedcomp.c sedexec.c` | Two-unit link and substitution |
| qprint 1.1-1 | `qprint.c getopt.c` | Quoted-printable decoding |
| urlencode 1.6.0-1 | `-I/ram/src/urlencode src/main.c` | Percent-encoding a finite pipe from the compiled SDK probe |

The last two snapshots use a generated project `config.h`. The test removes
its own consumed cache inputs and temporary executables in the disposable
emulator to fit RAMFS. Keeping every archive alongside extracted trees
can exhaust the 64-node or 640 KiB limits. This checks guest compilation
and sample outputs under Unicorn. Package installation, hardware and
arbitrary upstream build recipes are outside this test.
