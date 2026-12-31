# Keep the native AUR environment on SD

The full Tang kernel can save one working [native xaur installation](aur_sync.md)
to a new FAT32 file. A fresh kernel can restore it into RAMFS before the
first prompt or on request. A cached package can then be rebuilt offline,
without another serial SDK upload. The initial SDK, client and reviewed
source pins still need host preparation.

## Save and restore

Use a trusted, backed-up SD card and a write-enabled FPGA image. Follow
[the bootstrap instructions](aur_sync.md#bootstrap-or-restore) to stage
TinyCC, pacman and xaur. After staging, use the XilianOS shell.

```text
xaur -S rot13
pacman -Qkk rot13
xenv save 0001
```

Wait for `Saved /sd/XAUR0001.ENV` before restarting. Numbers have exactly
four decimal digits. A second save to 0001 returns `Slot occupied`. Use
`xenv save 0002` for a later copy. There is no background save, rotation
or automatic deletion. RAM changes since the last successful save are
lost at reset.

Boot the full kernel again, without staging any programs. With the
default build, run the first command below manually. If the boot banner
already says `Loaded /sd/XAUR0001.ENV`, skip that command.

```text
xenv load 0001
pacman -Qkk pacman
pacman -Qkk rot13
linux /ram/bin/rot13 XilianOS
```

For the example above both file checks should report zero altered files
and the program should print `KvyvnaBF`. To test the restored compiler
and source cache, remove the RAM copy and reinstall it.

```text
pacman -R --noconfirm rot13
xaur -S rot13
linux /ram/bin/rot13 XilianOS
```

The saved slot stays intact. To switch to an older copy, start with a
fresh RAMFS and select its number. A new source pin or mirror endpoint
still requires a new client.

## Optional startup selection

The default kernel leaves slot selection to the shell. For a trusted card,
build with a fixed slot. These are alternative build-only commands.

```powershell
pwsh -NoProfile -File scripts/build.ps1 -Pack -RestoreEnv 0001
pwsh -NoProfile -File scripts/build_hd.ps1 -RestoreEnv 0001
pwsh -NoProfile -File scripts/build_spi.ps1 -RestoreEnv 0001
```

`scripts/provision_sd.ps1` also accepts the option and only builds by
default. For a volatile serial boot, `scripts/boot.ps1 -Port COM4 -RestoreEnv 0001`
builds and uploads a kernel to the selected loader port. Use the actual
port. The option cannot be combined with `-Attach` or `-ShellOnly`.
PC and legacy recovery kernels do not implement xenv.

The selected kernel tries just that file after initialization, before
the first prompt. If it is missing, corrupt or unreadable, the shell
remains available. Use `xenv load 0002` to try another slot after a
failure. Saving 0002 does not change the startup selection. The boot
order and [HD recovery controls](hd_boot.md) are unchanged. No restored
program is launched by the startup import.

## Contents and limits

All paths below are relative to `/ram`. The four files and three
directories at the top level must exist.

| Path | Saved content |
| --- | --- |
| `xtcc`, `xlib.o` | Native compiler and SDK runtime |
| `xaur`, `pm.conf` | Client with its pins and the pacman configuration |
| `bin/` | pacman and regular binaries, excluding XPM-owned entries |
| `db/local/<package>/` | Paired `desc` and `files` records, including `pacman-3.5.4-1` |
| `aur/<base>/` | Paired `.SRCINFO` and `src.tar.gz` cache files |

The snapshot omits unrelated top-level files, desktop notes, scratch
sources in `src/`, `repo/`, `cache/`, XPM ownership flags and open
descriptors. Review all files in `bin/` before saving. The format is
unencrypted and can contain private sources and executable code. Use
only snapshots from trusted media. CRC32 detects accidental damage and
does not authenticate code. Programs run with kernel privileges.

- `Incomplete environment` means the selected tree is missing required
  entries or has an unsupported layout, such as a pacman lock file.
  Finish the transaction and check the tree before saving.
- `RAM target occupied` means at least one of the seven destination names
  exists. Restore never merges trees. Unrelated RAMFS files survive.
- `No space left` can mean insufficient nodes or blocks. RAMFS still has
  64 nodes including the root and 640 KiB of data in 4 KiB blocks.
  The loader checks the complete record graph, sizes, CRC and capacity
  before allocating nodes. An invalid import leaves no partial tree.
- `save` retains its 192 KiB plus 16 byte limit. Only `xenv save` can
  publish a snapshot up to 648 KiB. It borrows the idle application
  arena at `0x100000` for encoding and `[0x200000,0x408000)` for the
  4096-sector overlay and index. No application may be running.
- Writes require a clean MBR FAT32 partition with two mirrored FATs,
  matching partition and volume lengths and a single root cluster at
  cluster 2 with a free directory entry. Fragmentation can exhaust the
  scan budget. The [publisher](../kernel/sd_publish.h) verifies the staged
  changes and writes the directory entry last. Keep power stable and
  leave the card inserted. FAT32 cannot guarantee recovery from a power
  cut. After `SD commit uncertain`, further publishing is blocked until
  restart. Check the card and the new file before retrying.

## File format

[XEV1](../kernel/ramfs_env.c) uses little-endian integers. The 16-byte
header `<4sIII` holds the ASCII magic, IEEE CRC32 of bytes from offset 8
through EOF, exact byte length and record count (at most 63). Each
72-byte record `<IHBB64s` holds payload length, permission bits, parent
number, type (4 directory, 8 regular) and NUL-terminated name. Parent
zero is the virtual root. Other parent numbers refer to earlier records
starting at one. File payloads follow the table in record order.

## Reproduce without hardware

Prepare the tools and a rot13 3-3 client as in [xaur](aur_sync.md).
Use a Python environment with Unicorn and set `$client` to the offline
client build directory. Run the following in the XilianOS repository.

```powershell
pwsh -NoProfile -File scripts/build.ps1 -Pack
Copy-Item -LiteralPath build/XilianOS.bin -Destination build/env-manual.bin
pwsh -NoProfile -File scripts/build_hd.ps1 -RestoreEnv 0001
pwsh -NoProfile -File tests/publish.ps1
python -B tests/sd_model.py build/env-manual.bin
python -B tests/xenv_i386.py --kernel build/env-manual.bin --auto build/XilianOS.bin --client "$client/stage.elf"
```

For the download path, prepare a client with `--sync rot13 --host 192.168.1.8 --port 8080`
and set `$mirrorClient` to the resulting directory. The test uses a local
HTTP server, a simulated ESP-AT interface and a synthetic SDHC card.

```powershell
python -B tests/xenv_i386.py --kernel build/env-manual.bin --auto build/XilianOS.bin --network "$mirrorClient" --rtl
```

The guest tests cover separate boots, occupied destinations, missing and
corrupt slots, malformed records with recomputed checksums, node exhaustion,
a second save and rebuilding offline. On a copy of the simulated card the
test rejects the final directory write for slot 0002. It checks that both
`xenv save` and `save` block further writes, then boots again and runs
rot13 from slot 0001. The unpublished data can still occupy FAT clusters.
This test models a rejected sector write and cannot predict power loss.

The optional `--rtl` step needs Verilator and the adjacent Xilian32
checkout. It checks the compact CPU against the recorded SD port operations
during restore and the UART output through the rebuild. The FPGA SD
controller, physical card and radio require separate hardware validation.
