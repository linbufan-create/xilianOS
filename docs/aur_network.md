# AUR source downloads over COM2

A host fetches a reviewed AUR snapshot. A small i386 program on XilianOS
requests its metadata and source archive from a private HTTP mirror, checks
the pinned SHA-256 digest in RAM and populates the [xaur](aur_client.md)
cache. Only the downloader and the client need to arrive over COM1.
This is a split implementation. Git, Internet HTTPS and mirror preparation
still run on a trusted host. There is no guest Git, TLS, Wi-Fi enrollment,
general socket API or automatic installation here.

## Prepare one snapshot

Use the [xos-cc tools](compiler.md) and Git from the OS checkout. Cache
the [client's tinf dependency](aur_client.md) once. Replace the example
IP with the address of the host on a trusted private LAN.

```powershell
python -B ports/aur/network/mirror.py rot13 --host 192.168.1.8 --port 8080
python -B scripts/prepare_tinf.py
python -B ports/aur/client/build.py
```

Set `$mirror` and `$client` to the respective directories printed by these
commands. Running the client build without `--stage` or `--fetch` creates a client
courier without any packages. For an offline mirror, append
`--snapshot PATH` to the first command. As with the
[automatic builder](aur.md), a trusted local Git clone supplies HEAD blobs,
and a plain directory supplies `.SRCINFO` and all named source files.
Online inputs can be AUR Git blobs or supported GitHub tag archives.
The mirror uses the same metadata checks and verifies the declared
SHA-256/384/512 checksums. It skips no checksums and does not run PKGBUILD,
hooks or downloaded C code. For packages with only MD5 or SHA-1 metadata,
use the offline client courier if the automatic builder has an independent
reviewed SHA-256 pin. The mirror does not import those legacy exceptions.

Inspect `manifest.json`, the revision, source and checksums before use.
Upstream checksums alone cannot establish authorship or safety. Share
only the generated `public` directory and stop the server after use.

```powershell
python -m http.server 8080 --bind 192.168.1.8 --directory "$mirror/public"
```

The sole file `public/rot13.bin` is the byte concatenation of the original
ASCII metadata (up to 8192 bytes) and a deterministic gzip/ustar containing
the selected source files (up to 96 KiB compressed, 256 KiB expanded,
24 files). A new version or endpoint requires a new `download.elf`.
It embeds the endpoint, package name, lengths and digest, never the body.
Transport is plaintext and unauthenticated. Use public source data only.
The digest binds the bytes to the trusted ELF, which must be delivered
separately. The guest shares the kernel's privileges.

## Run on XilianOS

Use a Tang build with [COM2](wifi.md), an idle ESP32-C3 running compatible
[ESP-AT passive TCP commands](https://docs.espressif.com/projects/esp-at/en/latest/esp32c3/AT_Command_Examples/TCP-IP_AT_Examples.html)
and a station already associated with IPv4. Check `wifi probe` and
`wifi status`. The downloader expects single-connection normal mode,
`CIPMUX=0`, `CIPDINFO=0`, and `AT+CIPRECVTYPE=1` support. It takes exclusive
control of COM2, resets the UART FIFOs, opens a TCP connection, requests
passive receive mode, sends an HTTP/1.0 GET and reads binary frames of
at most 128 bytes. The [ESP-AT receive length](https://docs.espressif.com/projects/esp-at/en/latest/esp32c3/AT_Command_Set/TCP-IP_AT_Commands.html#at-ciprecvlen-obtain-socket-data-length-in-passive-receiving-mode)
can include unused link slots after the primary length. Only empty slots
or zeroes are accepted there. After receiving `CONNECT`, the program attempts
to close the socket even if the final acknowledgement fails. There
is no fallback to another protocol. Use an ordinary static server with
a 200 response, headers at most 1024 bytes, no redirects or chunked coding.
Timeouts count UART polls and depend on the board and firmware.

In another terminal, with the XilianOS shell idle, send the two trusted
ELFs over the console. Select the actual console port.

```powershell
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$client/stage.elf"
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File "$mirror/download.elf"
```

Expect `Cached rot13 SHA256 OK`. The guest creates a new directory named
`/ram/aur/rot13`, writes `src.tar.gz` then `.SRCINFO`, and reads both back.
It refuses existing package directories. Repeat mirror preparation and
download for each dependency. The cache is volatile. The shell commands
below resolve dependencies and unpack without building or running sources.

```text
linux /ram/xaur list
linux /ram/xaur info rot13
linux /ram/xaur resolve rot13
linux /ram/xaur extract rot13
ls /ram/src/rot13
```

## Test without a board

Build the [HD kernel](hd_boot.md) first and use Python with Unicorn.
The default test uses a synthetic upstream fixture, an ephemeral loopback
HTTP server and a register model. Add an empty client courier to check
actual guest extraction. The optional `--mirror` test expects a single
self-contained package prepared for the example endpoint 192.168.1.8:8080.
The model routes its GET to loopback and never accesses that LAN address.

```powershell
python -B tests/aur_network_i386.py
python -B tests/aur_network_i386.py --large --client "$client/stage.elf"
python -B tests/aur_network_i386.py --mirror "$mirror" --client "$client/stage.elf"
```

For a reviewed rot13 3-3 mirror and an empty client, append `--tinycc` to
the last command after preparing the [TinyCC SDK](aur_tinycc.md). The same
guest then compiles the downloaded C file, creates a package, installs it,
checks the result and removes it.

The test checks the guest's raw write buffers and exercises absent COM2,
a failed connection acknowledgement, invalid or oversized receive lengths,
a redirect, an oversized frame, truncation, a changed body, fragmented reads
and an existing cache. It verifies each socket close attempt. The `--large`
fixture buffers over 65535 bytes in the radio model. The test does not
validate physical UART throughput,
radio firmware, board wiring or Wi-Fi reception.

## 中文速查

电脑端从 AUR Git 或可信本地快照读取元数据和源码，核对上游校验值后生成局域网镜像。
请只共享生成的 `public` 子目录。串口发送的下载器内置目标地址、长度和 SHA-256，
由 XilianOS 通过 COM2 上的 ESP-AT 模块下载源码，验证通过后写入 RAMFS。
已有缓存不会被覆盖。每个依赖都需要单独准备镜像并下载。
此路径已提供 Unicorn 和本机 HTTP 回环测试，实体无线模块仍待验证。
