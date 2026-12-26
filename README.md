# XilianOS 0.3-dev

**[English](#xilianos-0.3-dev-english) | [中文](#xilianos-0.3-dev-中文)**

---

## XilianOS 0.3-dev (English)

A single-task, 32-bit serial operating environment for Xilian-32 on the Tang Nano 20K.
Inspired by Cyrene.

The [kernel](kernel/main.c) runs in SDRAM on the FPGA. The [FAT32 backend](kernel/fs.c)
uses the onboard microSD slot. PowerShell handles terminal input and serial transport.
The shell loads trusted static ELF32 applications. RAMFS supports writes in SDRAM. SD file creation requires a separate, explicit operation. There is no multitasking or memory isolation.

## Connect to an already programmed board

In PowerShell 7, run the following from this checkout with the correct serial port.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

The terminal uses 562500 baud, 8N1. At an idle prompt Ctrl+C detaches. Each prompt
has a record separator (0x1E) before `xos> ` so text in a file cannot end a response.
Commands take at most 63 printable ASCII characters including the command itself.

| Command | Action |
| --- | --- |
| help | List commands |
| info | Show version and compiled hardware target |
| sd | Verify sector zero and show FAT32 partition, starting LBA and sector count |
| save /ram/note NOTE.TXT | Create a new file on a compatible SD card using a write-enabled FPGA build |
| mounts | Show fixed mount paths and access modes |
| mkdir /ram/docs | Create a volatile directory |
| write /ram/note hello | Create or replace a RAM file |
| append /ram/note ! | Append text, creating the file if absent |
| cp /sd/HELLO.ELF /ram/hello | Copy into a new RAM file |
| rm /ram/note | Remove a RAM file |
| rmdir /ram/docs | Remove an empty RAM directory |
| ls | List the SD root directory |
| ls /DOCS | List a directory, showing file sizes in bytes and available short aliases |
| cat /DOCS/README.TXT | Print text from a file |
| run :demo World | Load and call the bundled ELF32 demo |
| run :libc | Run the bundled C main, heap and printf example |
| run :libc / | Enumerate up to 128 directory entries with readdir |
| run :libc /TEST.TXT | Show size and read position, seek back to verify the first byte and report the end offset |
| run :sys | Check the heap, output and error returns, then deliberately exit with 42 |
| run :sys - | Read one line from stdin and echo it |
| run :sys /TEST.TXT | Check independent file offsets, close and descriptor reuse without printing file data |
| run /HELLO.ELF World | Load an executable from FAT32 and return to the shell |
| put TEXT | Replace the volatile RAM note (up to 59 characters) |
| get | Display the note |
| halt | Return to the ROM loader and close the terminal |

Each SD command remounts the first usable FAT32 primary partition
(MBR type 0x0B or 0x0C), or a FAT32 volume directly at LBA 0. Use an SDHC/SDXC
card with 512-byte sectors. GPT, extended partitions, exFAT and NTFS are unsupported.
Paths start at root. Spaces in a path are literal, with no surrounding quotes.
Use a short alias if a long name does not fit. Non-ASCII characters display as
question marks. Output normalizes newlines and replaces control bytes except tabs.
The console shows at most 128 entries or 8192 bytes of file data per command.
For listing and text display a 256-sector read budget bounds work on damaged media. A budget overrun reports a read error.

## VFS and RAMFS

The [VFS](kernel/vfs.c) owns four shared descriptors (3 through 6), access modes,
file positions and dispatch to [two backends](kernel/vfs.h). Shell commands,
the ELF loader and program syscalls use the same interface. Use `mounts` to
show the fixed routes. The `sd` command probes whether the card is present.

| Path | Storage | Lifetime |
| --- | --- | --- |
| /ram | [RAMFS](kernel/ramfs.c), read/write without a card | Until the kernel restarts |
| /sd | [FAT32](kernel/fs.c), read-only | Physical microSD |
| / and unprefixed paths | Legacy aliases for the FAT32 root | Physical microSD |

The two absolute mount names match whole components, case sensitively.
Root enumeration retains SD contents. Use `ls /ram` to see volatile files.
Use `/sd/ram` to reach a real SD directory named ram. There is no working directory.
RAMFS accepts nested directories and case-sensitive printable ASCII names up to
63 bytes per component, excluding slash, backslash, dot and dot-dot components.
The command line still has a 63-byte total limit. For write, append and cp, the
first path ends at the first space. Text is stored without an added newline.

```text
mkdir /ram/work
write /ram/work/note Xilian
append /ram/work/note OS
cat /ram/work/note
run :libc /ram/work/note
rm /ram/work/note
rmdir /ram/work
```

With a trusted HELLO.ELF on the card, try `cp /sd/HELLO.ELF /ram/demo` and
`run /ram/demo World`. Copy requires a new destination and removes an incomplete
copy on error. Applications can also create files in /ram, exit, and leave them
for the shell or the next program. Closing an open file releases its descriptor.
Removing an open object returns EBUSY. Nonempty directories return ENOTEMPTY.

The 640 KiB data pool uses 160 blocks of 4096 bytes at [0x60000, 0x100000),
between ELF staging and the app arena. Kernel BSS holds metadata for 63 files
and directories plus the mount root. Empty files consume no blocks. A write
past EOF zero-fills the gap. Each write checks total space before allocating,
so ENOSPC preserves the file and cursor for that call. An earlier successful
truncate or write is independent. There are no ownership checks or permissions
beyond mount policy and descriptor mode. Only run trusted applications.

## ELF32 applications

Only run trusted code. Applications share SDRAM and hardware access with the kernel.
Applications use the XilianOS call gate described below. Linux binaries that use
int 0x80, dynamic linking or a Linux libc need a port. There is no process isolation or timeout.
A fault or HLT returns to the ROM, and a hung app may require a board reset.

If the board boots v0.2 from flash, attach and issue `halt` first. Then use the
commands below to build and temporarily upload this development kernel at XL32 READY.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

Try `run :demo World` without a card. The kernel passes the complete embedded
ELF file through the same validator and segment loader as a file from FAT32.
To use the SD path, place build/HELLO.ELF in the FAT32 root using a card reader
while the board is off. After booting the development kernel use
`run /HELLO.ELF "two words"`. Output includes `Hello from ELF32 two words`
and `Exit 0`. The parser accepts eight words including the path and double quotes
around a complete word. The console line limit still applies.

Use [hello.c](apps/hello.c) as a starting point. Build a separate app from the repo root:

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Source apps/hello.c -Output build/MYAPP.ELF
readelf -h -l build/MYAPP.ELF
```

- [ABI v1](apps/xos.h) calls the ELF entry as i386 cdecl with argc, a null-terminated
  argv vector and the console API. Return a signed int to resume the shell.
  The [linker script](apps/app.ld) uses xos_main as entry. Use the compact core's
  instruction subset. ELF machine type alone does not guarantee CPU compatibility.
- [The loader](kernel/elf32.c) accepts little-endian i386 ET_EXEC up to 128 KiB
  and 16 program headers. It validates ordered, nonoverlapping PT_LOAD ranges
  and a file-backed executable entry before copying any segment. It clears BSS
  on each launch. PT_DYNAMIC, PT_INTERP and PT_TLS are unsupported.
- The kernel ends before 0x40000. Files stage at 0x40000..0x5ffff. The application
  region is [0x100000, 0x780000), with a downward stack from 0x7eff00.
  The next 256 bytes hold argv and argument strings.
  The kernel retains the top 64 KiB. These are conventions, not hardware guards.
  ELF reads have a separate 512-sector budget after open.
- The implementation uses [xv6 format definitions](third_party/xv6/README.md).
  References include the [ELF program header specification](https://gabi.xinuos.com/elf/07-pheader.html)
  and [Linux binfmt_elf](https://github.com/torvalds/linux/blob/master/fs/binfmt_elf.c).

## Writing C applications with the bundled libc

The [small static library](libc/) supplies a startup shim for ordinary C programs.
Build [libdemo.c](apps/libdemo.c) or substitute your own source file.

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Libc -Source apps/libdemo.c -Output build/LIBC.ELF
```

The script builds libc.a with Clang and ar in an isolated build directory. LLD links
the required functions into a standalone ELF32 file. No shared library is needed
on the card. The bundled `run :libc` uses this same example without a card reader.
Without `-Libc`, applications still supply their own xos_main.

For example, this application reads one line from a FAT32 file passed as argv[1].
Save it as first.c, build with `-Libc -Source first.c -Output build/FIRST.ELF`,
copy the executable to the card and use `run /FIRST.ELF /TEST.TXT`.

```c
#include <stdio.h>
#include <errno.h>

int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return errno;
  char line[96];
  if (fgets(line, sizeof line, f)) printf("%s", line);
  int error = ferror(f) ? errno : 0;
  if (fclose(f) && !error) error = errno;
  return error;
}
```

The [headers](libc/include/) define the supported subset.

- Streams are unbuffered. fopen accepts r, w, a and their update (+) and binary
  (b) variants. Only /ram accepts writable modes. Use fread, fgets, fgetc, ftell,
  fseek, rewind, feof, ferror, clearerr and fclose. File input preserves CR and LF.
  fwrite, fputs and fprintf can target the console or a writable RAM file.
  For append mode every write goes to the current end even after seeking.
- printf, fprintf and snprintf support %d, %i, %u, %x, %X, %s, %c and %%,
  decimal field widths up to 4096 and numeric zero padding. There is no precision,
  length modifier or floating-point formatting.
- open, read, write, close and lseek operate on descriptors. stat supplies size
  and synthesized mode bits. Use mkdir, unlink and rmdir in /ram. For directories use opendir, readdir and
  closedir. Copy names before the next readdir on that stream. Set errno to zero
  before reading to distinguish end of directory from an error on a null return.
- The allocator uses 16-byte alignment, splits and coalesces free blocks and
  releases the free tail with brk. Use malloc, calloc, realloc and free without
  changing the break separately. Basic string and memory functions, exit and
  single-task errno are included. Descriptor calls convert negative errors to
  -1 and set errno. This is a freestanding subset for the XilianOS ABI.

## System calls on the compact core

Include [apps/syscall.h](apps/syscall.h) and pass the API pointer from xos_main.
The original v1 fields remain at the same offsets. Applications using the appended
gate require a kernel built with this extension. The earlier ELF-only build cannot
provide it. The gate is an ordinary indirect call on this CPU. It switches back to
the kernel stack without a hardware privilege transition. Only run trusted programs.

The [Linux i386 numbers](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)
and [register convention](https://man7.org/linux/man-pages/man2/syscall.2.html)
inform this subset. EAX carries the number and then the result. EBX, ECX and EDX
hold up to three arguments. Errors are negative errno values, with raw brk semantics.

| Number | Wrapper (after the API pointer) | XilianOS behavior |
| --- | --- | --- |
| 1 | xos_exit(status) | Discard the app stack, close files, show signed status and resume the shell |
| 3 | xos_read(fd, buf, count) | Read a line on 0 or up to 4096 bytes per file read. Returns bytes read, 0 at EOF |
| 4 | xos_write(fd, buf, count) | Write to UART on 1 or 2, or write bytes to a writable RAM file |
| 5 | xos_open(path, flags) | Use 0 for read-only, XOS_O_DIRECTORY for directories or RAM flags below. Four shared slots (fd 3 through 6) have independent cursors |
| 6 | xos_close(fd) | Close a descriptor. Slots 0 through 2 stay reserved even after close |
| 10 | xos_unlink(path) | Remove a closed RAM file |
| 19 | xos_lseek(fd, offset, whence) | Return the new signed 32-bit file position relative to start (0), current (1) or end (2) |
| 39 | xos_mkdir(path, mode) | Create a RAM directory. Mode is ignored |
| 40 | xos_rmdir(path) | Remove an empty, closed RAM directory |
| 45 | xos_brk(address) | Return the resulting break. Pass 0 to query. Invalid requests return the old break |
| 106 | xos_stat(path, st) | Fill an XilianOS size/type record and return 0 |
| 141 | xos_getdents(fd, ent) | Return one XilianOS directory record in bytes, or 0 at end |

For RAM files use O_RDONLY, O_WRONLY or O_RDWR with optional O_CREAT, O_EXCL
(with O_CREAT), O_TRUNC or O_APPEND (both require write access). See
[fcntl.h](libc/include/fcntl.h) or the XOS_O_ equivalents for direct syscalls.

The [record layouts](apps/fileabi.h) are specific to XilianOS. Paths are at most
255 bytes before the terminator. Seek past EOF is allowed. The next read returns
zero until the cursor is moved back into the file. Actual FAT chain traversal
is deferred until read and shares its 256-sector I/O budget. A distant seek on
a large fragmented file can therefore succeed and the following read fail with
EIO. A directory step has a 64-sector budget. All handles close at app exit.

The [break](https://man7.org/linux/man-pages/man2/brk.2.html) starts at the
16-byte aligned end of the highest loaded segment, including BSS. The maximum
is 0x780000. Growing the heap zeroes new bytes. Pointers must fit within the
application image/heap or the application stack and argument region. Checks
on syscall buffers cannot protect memory against direct machine instructions.
Both normal return and explicit exit close descriptors. RAM files remain available.

Stdin accepts up to 63 printable ASCII characters plus newline. Short reads
preserve the unused suffix. The terminal handles the 0x1e-prefixed read prompt
and sends EOT on redirected input exhaustion. Console output drops CR, translates
LF to CRLF and replaces 0x1e with a question mark to protect terminal framing.
Use a loop for file reads and handle short transfers. Ordinary descriptors cannot write to SD.

Common errors include -2 (missing file), -5 (I/O), -9 (invalid descriptor),
-14 (bad buffer), -22 (invalid name), -24 (descriptor limit), -30 (unsupported
open flags), -36 (path too long) and -38 (unknown call). See the
[example and self-test](apps/syscheck.c) and [dispatcher](kernel/syscall.c).

```c
#include "syscall.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  if (argc != 2) return 1;
  int fd = xos_open(os, argv[1], 0);
  if (fd < 0) return fd;
  char buf[128];
  int n;
  while ((n = xos_read(os, fd, buf, sizeof buf)) > 0) {
    if (xos_write(os, 1, buf, n) != n) xos_exit(os, 2);
  }
  xos_close(os, fd);
  return n;
}
```

## Build and upload

Use PowerShell 7, NASM, Clang, GNU ar, objcopy, objdump and LLD (or Windows rust-lld).
Use [Xilian-32 at 2a6cec4](https://github.com/linbufan-create/xilian32/tree/2a6cec4086df4d0fd4c2eba4d1d1cca883296b58).
Scripts default to C:\Tools\x86_cpu_from_scratch. Pass -Hardware with a different checkout if needed.
The first build downloads [FatFs R0.16 by ChaN](https://elm-chan.org/fsw/ff/) into
build/ff16.zip. [The preparation script](scripts/fatfs.ps1) checks SHA-256 before extracting,
retains upstream notices, enables long filename support with CP437 and keeps
one cluster count division from becoming an unsupported BSF instruction on the compact CPU.
Keep the archive for offline rebuilds. See [LICENSE](LICENSE) and the dependency notices.

```powershell
pwsh -NoProfile -File scripts/build.ps1
```

The output is build/XilianOS.bin. At XL32 READY use the following to build,
upload a temporary kernel, then open the console.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

## SD kernel boot

The FPGA ROM still accepts a pROM guest of at most 32 KiB. It starts a small
[read-only first stage](boot/stage1.c) at 0x2000. This stage reads XOSBOOT.BIN
from the FAT32 root into 0x40000, validates it and copies a short
[handoff routine](boot/handoff.asm) to 0x80000. The routine copies the payload
over the first stage, resets ESP to 0x800000 and jumps to 0x2000. The SDK
startup clears the new BSS. A missing file, read error, invalid header or CRC
failure returns to XL32 READY. Use only trusted cards. CRC detects corruption
and does not authenticate executable code.

The [packer](scripts/pack_kernel.py) emits XOS1 magic followed by three
little-endian 32-bit words (load address 0x2000, payload byte length and IEEE
CRC32 of the payload), then the flat kernel. The format caps payloads at
192 KiB and the build checks that BSS ends by 0x40000. The first stage limits
FAT traversal to 1536 sector reads after opening the file. Fragmentation can
therefore affect which files boot. Use Python 3 for packing.

From the OS checkout with the matching hardware branch and Gowin installed:

```powershell
pwsh -NoProfile -File scripts/build_stage1.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -BootImage ./build/stage1.bin -SdWrite
```

The build generates a .fs file without programming the board. Use Gowin
**SRAM Program** for a temporary configuration. The default without -SdWrite
also boots a prepared SD card but blocks writes. To prepare the card using a
reader, copy build/XOSBOOT.BIN into the FAT32 root with the board off.
Alternatively, with the write-enabled bitstream running and the board at
XL32 READY, create a new file through the board:

```powershell
pwsh -NoProfile -File scripts/provision_sd.ps1 -Install -Port COM4
```

Without -Install this only builds the [temporary provisioning guest](boot/provision.c).
Installation requires an absent XOSBOOT.BIN. Wait for XOSBOOT.BIN VERIFIED and
XL32 READY. Reload the same .fs into SRAM to test automatic startup without a
serial kernel upload. Attach with scripts/boot.ps1 -Port COM4 -Attach.
The halt command returns to the ROM. A power cycle discards an SRAM configuration
and restores whatever was previously programmed in external Flash.

## Creating files on FAT32

The VFS exposes /sd as read-only to applications and ordinary shell commands.
The explicit shell command below copies a nonempty RAM file to a **new** SD root
file. A name collision returns Already exists. There is no overwrite, deletion,
directory creation, append or in-place modification on the card.

```text
write /ram/note XilianOS-SD-test
save /ram/note XOSTEST.TXT
cat /sd/XOSTEST.TXT
```

- Use an uppercase 8.3 name with letters, digits or underscore. The maximum file
  size is 192 KiB plus 16 bytes. Use a backed-up, clean, healthy SDHC/SDXC card
  with an MBR FAT32 partition, two mirrored FATs and root cluster 2 contained
  in one cluster with a free entry. The volume and partition lengths must match.
  Read-only access also works on supported superfloppies. Writes do not.
- [Publication](kernel/sd_publish.h) uses FatFs create-new and sync on an
  [in-memory sector overlay](kernel/sd_overlay.h) with 512 slots in the inactive
  app arena. It checks file contents, existing directory bytes, allocation
  changes and affected FAT copies before physical writes. A fragmented
  allocation may exceed the overlay or scan budget and fail before commit.
- The commit writes data, secondary FAT, primary FAT, advisory FSInfo hints
  if present, then the directory entry. It checks each sector by readback,
  remounts and compares the whole file. A commit error disables further
  publication for the session. Check the card offline before retrying.
  FAT32 does not journal these changes. Removal or power loss can leak clusters,
  split the FAT copies or damage a directory. Never interrupt an active write.
  Trusted native programs retain direct port access on this CPU.

## Board checks

See [SD boot checks](tests/sd_boot.md) for the tested artifacts and limitations.

On a running kernel with a card inserted, run the first test. Omit -Attach at
XL32 READY to upload first. Omit -CheckSD to skip physical media. The test
overwrites the RAM note, checks shell behavior and returns to XL32 READY.
The second test uploads a separate kernel using a synthetic disk in place of SPI.

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Test -CheckSD
pwsh -NoProfile -File tests/board.ps1 -Port COM4
```

[The fixture](tests/fixture.c) exercises a second primary partition, a fragmented
file with CRLF across clusters, prompt-like text, control bytes, an empty file,
a missing path and an injected sector failure. Both tests finish in the loader.
Reload the SRAM bitstream to repeat the SD boot test.
The board fixture also loads four separately linked ELF files, checks a negative exit
status and repeated launches, and rejects invalid and unreadable files. It runs
SYSCHECK.ELF from the fixture to read another file across a cluster boundary.
It checks descriptor exhaustion, exit cleanup, stdin echo, missing files and
injected I/O errors. [LIBTEST.ELF](tests/libc_check.c) checks formatted I/O, heap reuse,
metadata, directory iteration, simultaneous handles, seeks across fragmented data,
EOF, errors and read-only enforcement. On failure its exit code is the source line.
These are synthetic FAT32 sectors on the actual CPU. Run `pwsh -NoProfile -File tests/elf32.ps1`
with host GCC for independent header mutations and segment-copy checks.
The board fixture also exercises mixed mounts, append and cross-block writes,
descriptor cleanup, failed copy cleanup and ELF execution from RAMFS.
Run `pwsh -NoProfile -File tests/ramfs.ps1` with GCC for full-pool and node
exhaustion, rollback, zero filling and reuse in a host memory array.
After `scripts/build.ps1 -Pack`, run `pwsh -NoProfile -File tests/publish.ps1`
with GCC. The synthetic MBR disk tests the actual FatFs backend, header and CRC
rejection, duplicate names, mismatched FATs, and a failed write at each commit
position. These checks simulate returned I/O failures, not a torn sector or
physical power loss.

---

## XilianOS 0.3-dev (中文)

星璃 OS 0.3 开发版。为 Tang Nano 20K 上的 Xilian-32 设计的单任务 32 位串行操作环境。灵感来自昔涟。

[内核](kernel/main.c)运行在 FPGA 的 SDRAM 中。[FAT32 后端](kernel/fs.c)使用板载 microSD 槽。PowerShell 处理终端输入和串口传输。Shell 加载受信任的静态 ELF32 应用。RAMFS 支持 SDRAM 中的写入。SD 文件创建需要单独的显式操作。没有多任务或内存隔离。

## 连接已编程的开发板

在 PowerShell 7 中，从本检出目录使用正确的串口运行以下命令。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

终端使用 562500 波特率，8N1。在空闲提示符下 Ctrl+C 断开连接。每个提示符在 `xos> ` 前有记录分隔符 (0x1E)，这样文件中的文本就无法终止响应。命令最多 63 个可打印 ASCII 字符，包括命令本身。

| 命令 | 动作 |
| --- | --- |
| help | 列出命令 |
| info | 显示版本和编译的硬件目标 |
| sd | 验证扇区零并显示 FAT32 分区、起始 LBA 和扇区数 |
| save /ram/note NOTE.TXT | 使用支持写入的 FPGA 构建在兼容 SD 卡上创建新文件 |
| mounts | 显示固定挂载路径和访问模式 |
| mkdir /ram/docs | 创建易失性目录 |
| write /ram/note hello | 创建或替换 RAM 文件 |
| append /ram/note ! | 追加文本，若文件不存在则创建 |
| cp /sd/HELLO.ELF /ram/hello | 复制到新 RAM 文件 |
| rm /ram/note | 删除 RAM 文件 |
| rmdir /ram/docs | 删除空 RAM 目录 |
| ls | 列出 SD 根目录 |
| ls /DOCS | 列出目录，显示文件大小（字节）和可用的短别名 |
| cat /DOCS/README.TXT | 打印文件中的文本 |
| run :demo World | 加载并调用捆绑的 ELF32 演示程序 |
| run :libc | 运行捆绑的 C main、堆和 printf 示例 |
| run :libc / | 使用 readdir 枚举最多 128 个目录项 |
| run :libc /TEST.TXT | 显示大小和读取位置，回退以验证首字节并报告结束偏移 |
| run :sys | 检查堆、输出和错误返回，然后故意以 42 退出 |
| run :sys - | 从标准输入读取一行并回显 |
| run :sys /TEST.TXT | 检查独立文件偏移、关闭和描述符重用，不打印文件数据 |
| run /HELLO.ELF World | 从 FAT32 加载可执行文件并返回 shell |
| put TEXT | 替换易失性 RAM 备注（最多 59 个字符） |
| get | 显示备注 |
| halt | 返回 ROM 加载器并关闭终端 |

每个 SD 命令重新挂载第一个可用的 FAT32 主分区（MBR 类型 0x0B 或 0x0C），或直接位于 LBA 0 的 FAT32 卷。使用具有 512 字节扇区的 SDHC/SDXC 卡。不支持 GPT、扩展分区、exFAT 和 NTFS。路径从根目录开始。路径中的空格是字面量，没有周围引号。如果长名称不适合，请使用短别名。非 ASCII 字符显示为问号。输出规范化换行符并替换控制字节（制表符除外）。控制台每条命令最多显示 128 个条目或 8192 字节的文件数据。对于列表和文本显示，256 扇区读取预算限制了对损坏介质的操作。预算超支会报告读取错误。

## 虚拟文件系统和 RAMFS

[VFS](kernel/vfs.c) 拥有四个共享描述符（3 到 6）、访问模式、文件位置和到[两个后端](kernel/vfs.h)的分派。Shell 命令、ELF 加载器和程序系统调用使用相同的接口。使用 `mounts` 显示固定路由。`sd` 命令探测卡是否存在。

| 路径 | 存储 | 生命周期 |
| --- | --- | --- |
| /ram | [RAMFS](kernel/ramfs.c)，无卡时读写 | 直到内核重启 |
| /sd | [FAT32](kernel/fs.c)，只读 | 物理 microSD |
| / 和未加前缀的路径 | FAT32 根的传统别名 | 物理 microSD |

两个绝对挂载名称匹配完整组件，区分大小写。根枚举保留 SD 内容。使用 `ls /ram` 查看易失性文件。使用 `/sd/ram` 访问名为 ram 的真实 SD 目录。没有工作目录。RAMFS 接受嵌套目录和区分大小写的可打印 ASCII 名称，每个组件最多 63 字节，排除斜杠、反斜杠、点和点点组件。命令行仍有 63 字节总限制。对于 write、append 和 cp，第一个路径在第一个空格处结束。文本存储时不添加换行符。

```text
mkdir /ram/work
write /ram/work/note Xilian
append /ram/work/note OS
cat /ram/work/note
run :libc /ram/work/note
rm /ram/work/note
rmdir /ram/work
```

卡上有受信任的 HELLO.ELF 时，尝试 `cp /sd/HELLO.ELF /ram/demo` 和 `run /ram/demo World`。复制需要新目标，出错时删除不完整的副本。应用程序也可以在 /ram 中创建文件，退出，并将它们留给 shell 或下一个程序。关闭打开的文件会释放其描述符。删除打开的对象返回 EBUSY。非空目录返回 ENOTEMPTY。

640 KiB 数据池使用 160 个 4096 字节的块，位于 [0x60000, 0x100000)，在 ELF 暂存和应用区之间。内核 BSS 保存 63 个文件和目录的元数据，加上挂载根。空文件不消耗块。超出 EOF 的写入用零填充间隙。每次写入在分配前检查总空间，因此 ENOSPC 保留该调用的文件和光标。之前成功的截断或写入是独立的。没有所有权检查或权限，除了挂载策略和描述符模式。只运行受信任的应用程序。

## ELF32 应用程序

只运行受信任的代码。应用程序与内核共享 SDRAM 和硬件访问。应用程序使用下面描述的星璃 OS 调用门。使用 int 0x80、动态链接或 Linux libc 的 Linux 二进制文件需要移植。没有进程隔离或超时。故障或 HLT 返回 ROM，挂起的应用可能需要板复位。

如果板子从闪存启动 v0.2，先附加并发出 `halt`。然后使用以下命令在 XL32 READY 构建并临时上传此开发内核。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

尝试在没有卡的情况下运行 `run :demo World`。内核将完整的嵌入式 ELF 文件通过相同的验证器和段加载器，就像来自 FAT32 的文件一样。要使用 SD 路径，在板关闭时使用读卡器将 build/HELLO.ELF 放在 FAT32 根目录。启动开发内核后使用 `run /HELLO.ELF "two words"`。输出包括 `Hello from ELF32 two words` 和 `Exit 0`。解析器接受八个单词，包括路径和完整单词周围的双引号。控制台行限制仍然适用。

使用 [hello.c](apps/hello.c) 作为起点。从仓库根目录构建单独的应用程序：

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Source apps/hello.c -Output build/MYAPP.ELF
readelf -h -l build/MYAPP.ELF
```

- [ABI v1](apps/xos.h) 以 i386 cdecl 调用 ELF 入口，带有 argc、空终止的 argv 向量以及控制台 API。返回带符号的 int 以恢复 shell。[链接器脚本](apps/app.ld)使用 xos_main 作为入口。使用紧凑核心的指令子集。仅 ELF 机器类型不能保证 CPU 兼容性。
- [加载器](kernel/elf32.c)接受小端 i386 ET_EXEC，最大 128 KiB，16 个程序头。它在复制任何段之前验证有序、非重叠的 PT_LOAD 范围和文件支持的可执行入口。它在每次启动时清除 BSS。不支持 PT_DYNAMIC、PT_INTERP 和 PT_TLS。
- 内核在 0x40000 之前结束。文件暂存在 0x40000..0x5ffff。应用区域是 [0x100000, 0x780000)，堆栈从 0x7eff00 向下增长。接下来的 256 字节保存 argv 和参数字符串。内核保留顶部 64 KiB。这些是约定，不是硬件保护。ELF 读取在打开后有单独的 512 扇区预算。
- 实现使用 [xv6 格式定义](third_party/xv6/README.md)。参考资料包括 [ELF 程序头规范](https://gabi.xinuos.com/elf/07-pheader.html)和 [Linux binfmt_elf](https://github.com/torvalds/linux/blob/master/fs/binfmt_elf.c)。

## 使用捆绑的 libc 编写 C 应用程序

[小型静态库](libc/)为普通 C 程序提供启动垫片。构建 [libdemo.c](apps/libdemo.c) 或替换为你自己的源文件。

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Libc -Source apps/libdemo.c -Output build/LIBC.ELF
```

脚本在隔离的构建目录中使用 Clang 和 ar 构建 libc.a。LLD 将所需函数链接到独立的 ELF32 文件中。卡上不需要共享库。捆绑的 `run :libc` 使用相同的示例，无需读卡器。没有 `-Libc`，应用程序仍提供自己的 xos_main。

例如，这个应用程序从作为 argv[1] 传入的 FAT32 文件读取一行。将其保存为 first.c，使用 `-Libc -Source first.c -Output build/FIRST.ELF` 构建，将可执行文件复制到卡上并使用 `run /FIRST.ELF /TEST.TXT`。

```c
#include <stdio.h>
#include <errno.h>

int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return errno;
  char line[96];
  if (fgets(line, sizeof line, f)) printf("%s", line);
  int error = ferror(f) ? errno : 0;
  if (fclose(f) && !error) error = errno;
  return error;
}
```

[头文件](libc/include/)定义支持的子集。

- 流是无缓冲的。fopen 接受 r、w、a 及其更新 (+) 和二进制 (b) 变体。只有 /ram 接受可写模式。使用 fread、fgets、fgetc、ftell、fseek、rewind、feof、ferror、clearerr 和 fclose。文件输入保留 CR 和 LF。fwrite、fputs 和 fprintf 可以针对控制台或可写 RAM 文件。对于追加模式，即使 seek 后每次写入也 goes 到当前末尾。
- printf、fprintf 和 snprintf 支持 %d、%i、%u、%x、%X、%s、%c 和 %%，十进制字段宽度最多 4096，数字零填充。没有精度、长度修饰符或浮点格式。
- open、read、write、close 和 lseek 在描述符上操作。stat 提供大小和合成的模式位。在 /ram 中使用 mkdir、unlink 和 rmdir。对于目录使用 opendir、readdir 和 closedir。在该流的下一个 readdir 之前复制名称。读取前将 errno 设置为零，以区分目录结束和空返回时的错误。
- 分配器使用 16 字节对齐，分割和合并空闲块，并使用 brk 释放空闲尾部。使用 malloc、calloc、realloc 和 free，无需单独更改断点。包含基本的字符串和内存函数、exit 和单任务 errno。描述符调用将负错误转换为 -1 并设置 errno。这是星璃 OS ABI 的独立子集。

## 紧凑核心上的系统调用

包含 [apps/syscall.h](apps/syscall.h) 并从 xos_main 传递 API 指针。原始 v1 字段保留在相同的偏移处。使用附加门的应用程序需要构建此扩展的内核。早期的仅 ELF 构建无法提供它。门是此 CPU 上的普通间接调用。它在没有硬件特权转换的情况下切换回内核堆栈。只运行受信任的程序。

[Linux i386 编号](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)和[寄存器约定](https://man7.org/linux/man-pages/man2/syscall.2.html) informs this subset. EAX 携带编号，然后是结果。EBX、ECX 和 EDX 最多保存三个参数。错误是负 errno 值，具有原始 brk 语义。

| 编号 | 包装器（API 指针后） | 星璃 OS 行为 |
| --- | --- | --- |
| 1 | xos_exit(status) | 丢弃应用堆栈，关闭文件，显示带符号状态并恢复 shell |
| 3 | xos_read(fd, buf, count) | 在 0 上读取一行或每次文件读取最多 4096 字节。返回读取的字节数，EOF 时为 0 |
| 4 | xos_write(fd, buf, count) | 在 1 或 2 上写入 UART，或将字节写入可写 RAM 文件 |
| 5 | xos_open(path, flags) | 使用 0 表示只读，XOS_O_DIRECTORY 表示目录或下面的 RAM 标志。四个共享槽（fd 3 到 6）具有独立光标 |
| 6 | xos_close(fd) | 关闭描述符。槽 0 到 2 即使在关闭后仍保留 |
| 10 | xos_unlink(path) | 删除已关闭的 RAM 文件 |
| 19 | xos_lseek(fd, offset, whence) | 返回相对于开始 (0)、当前 (1) 或结束 (2) 的新带符号 32 位文件位置 |
| 39 | xos_mkdir(path, mode) | 创建 RAM 目录。模式被忽略 |
| 40 | xos_rmdir(path) | 删除空且已关闭的 RAM 目录 |
| 45 | xos_brk(address) | 返回结果断点。传递 0 以查询。无效请求返回旧断点 |
| 106 | xos_stat(path, st) | 填充星璃 OS 大小/类型记录并返回 0 |
| 141 | xos_getdents(fd, ent) | 以字节返回一个星璃 OS 目录记录，或在结束时返回 0 |

对于 RAM 文件，使用 O_RDONLY、O_WRONLY 或 O_RDWR，可选 O_CREAT、O_EXCL（与 O_CREAT 一起）、O_TRUNC 或 O_APPEND（两者都需要写访问）。参见 [fcntl.h](libc/include/fcntl.h) 或直接系统调用的 XOS_O_ 等效项。

[记录布局](apps/fileabi.h)是星璃 OS 特有的。路径在终止符之前最多 255 字节。允许 seek 超过 EOF。下一次读取返回零，直到光标移回文件中。实际的 FAT 链遍历推迟到读取，并共享其 256 扇区 I/O 预算。因此，在大型碎片文件上的远距 seek 可以成功，而随后的读取失败并返回 EIO。目录步骤有 64 扇区预算。所有句柄在应用退出时关闭。

[断点](https://man7.org/linux/man-pages/man2/brk.2.html)从最高加载段的 16 字节对齐结束处开始，包括 BSS。最大值是 0x780000。增长堆会将新字节清零。指针必须在应用程序映像/堆或应用程序堆栈和参数区域内。系统调用缓冲区上的检查无法保护内存免受直接机器指令的影响。正常返回和显式退出都关闭描述符。RAM 文件仍然可用。

Stdin 接受最多 63 个可打印 ASCII 字符加换行。短读取保留未使用的后缀。终端处理 0x1e 前缀的读取提示，并在重定向输入耗尽时发送 EOT。控制台输出丢弃 CR，将 LF 转换为 CRLF，并将 0x1e 替换为问号以保护终端帧。使用循环进行文件读取并处理短传输。普通描述符无法写入 SD。

常见错误包括 -2（文件缺失）、-5（I/O）、-9（无效描述符）、-14（坏缓冲区）、-22（无效名称）、-24（描述符限制）、-30（不支持的打开标志）、-36（路径太长）和 -38（未知调用）。参见[示例和自检](apps/syscheck.c)和[调度器](kernel/syscall.c)。

```c
#include "syscall.h"

int xos_main(int argc, const char *const argv[], const struct xos_api *os) {
  if (argc != 2) return 1;
  int fd = xos_open(os, argv[1], 0);
  if (fd < 0) return fd;
  char buf[128];
  int n;
  while ((n = xos_read(os, fd, buf, sizeof buf)) > 0) {
    if (xos_write(os, 1, buf, n) != n) xos_exit(os, 2);
  }
  xos_close(os, fd);
  return n;
}
```

## 构建和上传

使用 PowerShell 7、NASM、Clang、GNU ar、objcopy、objdump 和 LLD（或 Windows rust-lld）。使用 [Xilian-32 at 2a6cec4](https://github.com/linbufan-create/xilian32/tree/2a6cec4086df4d0fd4c2eba4d1d1cca883296b58)。脚本默认为 C:\Tools\x86_cpu_from_scratch。如果需要，使用 -Hardware 传递不同的检出。首次构建将 [FatFs R0.16 by ChaN](https://elm-chan.org/fsw/ff/) 下载到 build/ff16.zip。[准备脚本](scripts/fatfs.ps1)在提取前检查 SHA-256，保留上游通知，启用 CP437 的长文件名支持，并防止一个簇计数除法成为紧凑 CPU 上不支持的 BSF 指令。保留归档以进行离线重建。参见 [LICENSE](LICENSE) 和依赖通知。

```powershell
pwsh -NoProfile -File scripts/build.ps1
```

输出是 build/XilianOS.bin。在 XL32 READY 时使用以下命令构建、上传临时内核，然后打开控制台。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

## SD 内核启动

FPGA ROM 仍然接受最多 32 KiB 的 pROM 客户机。它在 0x2000 启动一个小的[只读第一级](boot/stage1.c)。该级从 FAT32 根目录读取 XOSBOOT.BIN 到 0x40000，验证它并将一个短的[交接例程](boot/handoff.asm)复制到 0x80000。该例程将有效负载复制到第一级之上，将 ESP 重置为 0x800000 并跳转到 0x2000。SDK 启动清除新的 BSS。文件缺失、读取错误、无效头或 CRC 失败返回 XL32 READY。只使用受信任的卡。CRC 检测损坏，不认证可执行代码。

[打包器](scripts/pack_kernel.py)发出 XOS1 魔数，后跟三个小端 32 位字（加载地址 0x2000、有效负载字节长度和有效负载的 IEEE CRC32），然后是平面内核。格式将有效负载限制为 192 KiB，构建检查 BSS 在 0x40000 之前结束。第一级在打开文件后将 FAT 遍历限制为 1536 次扇区读取。因此碎片可能会影响哪些文件启动。使用 Python 3 进行打包。

从具有匹配硬件分支和 Gowin 安装的 OS 检出：

```powershell
pwsh -NoProfile -File scripts/build_stage1.ps1
pwsh -NoProfile -File scripts/build.ps1 -Pack
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -BootImage ./build/stage1.bin -SdWrite
```

构建生成 .fs 文件，无需编程板。使用 Gowin **SRAM Program** 进行临时配置。没有 -SdWrite 的默认值也可以启动准备好的 SD 卡，但阻止写入。要使用读卡器准备卡，在板关闭时将 build/XOSBOOT.BIN 复制到 FAT32 根目录。或者，在支持写入的位流运行且板处于 XL32 READY 时，通过板创建新文件：

```powershell
pwsh -NoProfile -File scripts/provision_sd.ps1 -Install -Port COM4
```

没有 -Install，这仅构建[临时配置客户机](boot/provision.c)。安装需要 XOSBOOT.BIN 不存在。等待 XOSBOOT.BIN VERIFIED 和 XL32 READY。将相同的 .fs 重新加载到 SRAM 以测试自动启动，无需串口内核上传。使用 scripts/boot.ps1 -Port COM4 -Attach 附加。halt 命令返回 ROM。电源循环丢弃 SRAM 配置并恢复先前编程在外部闪存中的任何内容。

## 在 FAT32 上创建文件

VFS 将 /sd 作为只读暴露给应用程序和普通 shell 命令。下面显式的 shell 命令将非空 RAM 文件复制到**新的** SD 根文件。名称冲突返回 Already exists。卡上没有覆盖、删除、目录创建、追加或原地修改。

```text
write /ram/note XilianOS-SD-test
save /ram/note XOSTEST.TXT
cat /sd/XOSTEST.TXT
```

- 使用大写的 8.3 名称，包含字母、数字或下划线。文件大小最大为 192 KiB 加 16 字节。使用已备份、干净、健康的 SDHC/SDXC 卡，具有 MBR FAT32 分区、两个镜像 FAT，根簇 2 包含在一个具有空闲条目的簇中。卷和分区长度必须匹配。只读访问也适用于支持的超软盘。写入不适用。
- [发布](kernel/sd_publish.h)在[内存扇区覆盖](kernel/sd_overlay.h)上使用 FatFs 创建新和同步，该覆盖在无效应用区中有 512 个槽。它在物理写入之前检查文件内容、现有目录字节、分配更改和受影响的 FAT 副本。碎片分配可能超出覆盖或扫描预算，并在提交前失败。
- 提交写入数据、辅助 FAT、主 FAT、如果存在的咨询 FSInfo 提示，然后是目录条目。它通过回读检查每个扇区，重新挂载并比较整个文件。提交错误会禁用会话的进一步发布。重试前离线检查卡。FAT32 不会记录这些更改的日志。移除或电源丢失可能会泄漏簇、拆分 FAT 副本或损坏目录。永远不要中断活动写入。受信任的本机程序在此 CPU 上保留直接端口访问。

## 板检查

参见 [SD 启动检查](tests/sd_boot.md)了解测试的工件和限制。

在运行内核且插入卡的情况下，运行第一个测试。在 XL32 READY 时省略 -Attach 以先上传。省略 -CheckSD 以跳过物理介质。测试覆盖 RAM 备注，检查 shell 行为并返回 XL32 READY。第二个测试使用合成磁盘代替 SPI 上传单独的内核。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Test -CheckSD
pwsh -NoProfile -File tests/board.ps1 -Port COM4
```

[测试夹具](tests/fixture.c)练习第二个主分区、跨簇的 CRLF 碎片文件、类似提示的文本、控制字节、空文件、缺失路径和注入的扇区失败。两个测试都在加载器中完成。重新加载 SRAM 位流以重复 SD 启动测试。板夹具还加载四个单独链接的 ELF 文件，检查负退出状态和重复启动，并拒绝无效和不可读的文件。它运行夹具中的 SYSCHECK.ELF 以跨簇边界读取另一个文件。它检查描述符耗尽、退出清理、stdin 回显、缺失文件和注入的 I/O 错误。[LIBTEST.ELF](tests/libc_check.c)检查格式化 I/O、堆重用、元数据、目录迭代、同时句柄、跨碎片数据的 seek、EOF、错误和只读强制执行。失败时其退出代码是源行。这些是实际 CPU 上的合成 FAT32 扇区。使用主机 GCC 运行 `pwsh -NoProfile -File tests/elf32.ps1` 进行独立的头变异和段复制检查。板夹具还练习混合挂载、追加和跨块写入、描述符清理、失败复制清理和从 RAMFS 执行 ELF。使用 GCC 运行 `pwsh -NoProfile -File tests/ramfs.ps1` 进行全池和节点耗尽、回滚、零填充和主机内存数组中的重用。在 `scripts/build.ps1 -Pack` 之后，使用 GCC 运行 `pwsh -NoProfile -File tests/publish.ps1`。合成 MBR 磁盘测试实际的 FatFs 后端、头和 CRC 拒绝、重复名称、不匹配的 FAT，以及每个提交位置的失败写入。这些检查模拟返回的 I/O 失败，而不是扇区撕裂或物理电源丢失。