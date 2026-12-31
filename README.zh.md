# XilianOS 0.3-dev

## XilianOS 0.3-dev (中文)

星璃 OS 0.3 开发版。为 Tang Nano 20K 上的 Xilian-32 设计的 32 位操作环境，支持串口和可选的屏幕输出。灵感来自昔涟。

启用第二串口的 Tang Nano 20K 可通过 [COM2 诊断](docs/wifi.md#中文速查) 做 `wifi loop` 内部回环测试。
接入已配置 ESP-AT 的 ESP32-C3 后，可用 `wifi probe`、`wifi status` 和 `wifi ip` 检查模块、连接状态和 IPv4 地址。

另有独立的 [GNU GRUB 启动版](docs/grub_pc.md)。在 QEMU 中从光盘镜像启动 i386 PC 内核，通过 Multiboot v1 进入 XilianOS。PC 版使用 COM1 串口和临时 RAMFS，保留 Tang Nano 20K 原有启动方式。

```powershell
pwsh -NoProfile -File scripts/build_pc.ps1
wsl -d Ubuntu --exec python3 -B scripts/grub_iso.py
wsl -d Ubuntu --exec python3 -B tests/grub_pc.py
```

[内核](kernel/main.c)运行在 FPGA 的 SDRAM 中。[FAT32 后端](kernel/fs.c)使用板载 microSD 槽。PowerShell 处理终端输入和串口传输。Shell 加载受信任的静态 ELF32 应用。RAMFS 支持 SDRAM 中的写入。SD 文件创建需要单独的显式操作。同一时刻只运行一个任务。父进程可以启动一个子进程并取得退出状态。进程之间没有硬件内存隔离。

用 [xos-cc 编译驱动](docs/compiler.md) 可以把普通 C 程序编译成适合星璃核紧凑版的 i386 ELF。它自动设置目标架构、链接精简 C 运行库，并将部分不支持的指令转换成紧凑核能执行的指令。以下示例需要运行完整版内核，串口号按实际情况选择。

```powershell
python -B scripts/xos_cc.py -o build/CC.ELF tests/cc/main.c tests/cc/stats.c
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/CC.ELF -Arguments XilianOS
```

示例统计字符串长度和元音数量，输出 `XilianOS: 8 bytes, 4 vowels`。驱动可处理多份源文件，暂时不能自动补齐缺失的系统调用、库和构建工具。

[离线包管理器 XPM](docs/packages.md) 将独立的 i386 程序安装到内存盘。输入 `xpm -Ss` 搜索内置软件包，`xpm -S uname` 安装，再输入 `uname -a` 查看系统信息。重启后需要重新安装。XPM 使用独立的内置目录。

[上游 pacman 移植](docs/pacman.md)将 Arch 的 pacman 3.5.4 前端和 libalpm 本地事务、数据库代码编译为同一个 Linux i386 ELF。完整版内核启动后，若未恢复开发环境快照，可在空闲串口上运行以下命令，向 RAMFS 写入程序、配置和自身的软件包记录。

```powershell
pwsh -NoProfile -File scripts/stage_pacman.ps1 -Port COM4
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

在板端输入 `pacman -Q` 查看包名和版本，`pacman -Qq` 只列名称，`pacman -Ql pacman` 列出文件。可用 `pacman -Qo /ram/bin/pacman` [查文件归属](docs/pacman.md#query-semantics)，加上 `-q` 只输出包名。安装欢迎程序后，执行 `pacman -Qi motd-data` 可以看到哪些已安装的程序依赖这个包。桌面 System 页面显示可执行文件是否就绪。本地包数据库与 XPM 分开。每次内核重启后需重新装入。已有 `/ram/db`、`/ram/pm.conf` 或 `/ram/bin/pacman` 时，初始化程序会拒绝覆盖。

[查找已安装的软件包](docs/pacman.md#searching-installed-packages)时，可以用 `pacman -Qs uname` 按描述找到 `machine`。移走原始安装包后仍可搜索。加 `-q` 只列包名。想查离线仓库里有哪些可安装的包，用 `pacman -Ss uname`。同一个数据库请始终使用新版客户端，旧版可能拒绝带有新描述字段的记录。

可以在电脑上[用 Git 和 makepkg 构建软件包](docs/pacman.md#build-vercmp-with-git-and-makepkg)。运行 `python -B scripts/makepkg_vercmp.py`，由 [PKGBUILD](ports/makepkg/vercmp/PKGBUILD) 调用交叉编译工具，生成 Arch 的 `vercmp` 版本比较工具及板端适配包。用 `python -B scripts/check_elf.py build/makepkg_vercmp.elf` 可先[检查 ELF 布局与初始栈](docs/uart_elf.md#offline-layout-check)，不会运行程序。指令集与系统调用还需实测。

在已经装入 pacman 的空闲板上，运行 `pwsh -NoProfile -File tests/makepkg_live.ps1 -Port COM4`。脚本用板端 pacman 在独立 RAMFS 目录安装、核验、运行并卸载 `vercmp`。Git 和 makepkg 在电脑上运行，板端没有 yay 或 Bash 版 makepkg。

对于可信的小型 C 程序，在电脑上运行 `python -B scripts/xaur.py --auto rot13`。[自动构建器](docs/aur.md#automatic-c-packages) 可读取部分 Make、CMake、Autoconf 和 Automake 声明，递归解析静态源码依赖，并用 `xos-cc` 交叉编译。它不会执行上游 shell 配方。[批量测试](docs/aur_batch.md) 分别记录构建、安装和执行结果。XilianOS 内的 [xmakepkg](docs/aur_guest.md) 已能从元数据和预编译的 ELF 生成 pacman 安装包。接口范围见[构建系统与时间支持](docs/aur_config.md)和[文件与内存接口](docs/aur_posix.md)。

在 XilianOS 里执行 [`xaur -S rot13`](docs/aur_sync.md)，客户端会读取 RAMFS 缓存，或从[局域网镜像](docs/aur_network.md)下载并校验源码。系统会解析依赖，用[原生 TinyCC SDK](docs/aur_sdk.md)编译并静态链接 i386 程序，再打包、调用 pacman 安装并核验文件。[编译器](docs/aur_compact.md)面向整数 C 程序。电脑负责准备 SDK、访问 AUR Git 和获取上游 HTTPS 源码。网络测试使用模拟的 ESP-AT 模块，实体 Tang Nano 20K 和 ESP32-C3 仍待验证。

在 Tang 完整版内核中，[`xenv save 0001`](docs/xenv.md) 可以把 TinyCC、xaur、pacman、已安装的程序、包数据库和源码缓存保存到 FAT32 卡上的新文件 `XAUR0001.ENV`。重启后用 `xenv load 0001` 恢复，也可在构建时指定 `-RestoreEnv 0001`，让内核在显示提示符前尝试读取可信快照。每次保存需要使用新编号，系统不会自动写卡。

目前有十一个经过审查的 [AUR 源码移植](docs/aur.md)。在电脑上运行 `python -B scripts/xaur.py -S csvquote-git ddate grepcidr hello hexd minised urlencode xdump --repo`，会核对 AUR 配方版本和上游源码，再用本地配方交叉编译。按[传输说明](docs/aur.md#install-by-name)把 `pm_aur.elf` 中的软件包放进板端 RAMFS，就可以按名称安装。考虑到命令行最多接受八个词，把八个程序分成两批。

```text
pacman -S --noconfirm csvquote ddate grepcidr hello
pacman -S --noconfirm hexd minised urlencode xdump
linux /ram/bin/hexd -p -w4 /ram/pm.conf
linux /ram/bin/minised s/options/XOS/ /ram/pm.conf
```

在电脑端构建命令末尾加 `--inbox qprint fex bgrep` 可同时构建另外三个软件包。按[单包传输步骤](docs/aur.md#one-extra-package)逐个发送 `pm_qprint.elf`、`pm_fex.elf` 和 `pm_bgrep.elf`。每次用 `pacman -U` 安装并核对成功，再移除自己的传输文件，给下一个包腾出位置。输入文件 `/ram/qp` 中若有 `X=69lian=21`，运行 `linux /ram/bin/qprint -d /ram/qp` 会输出 `Xilian!`。要从 `red:green:blue` 提取第二列，将这段文字存入 `/ram/fields`，再运行 `linux /ram/bin/fex -f /ram/fields :2`，输出为 `green`。`fex` 也能从管道读入，支持负索引、范围和组合选择，单行最多 4096 字节，暂不支持正则表达式。要在包含 `XOS-XOS` 的文件中搜索二进制模式，运行 `linux /ram/bin/bgrep -b 58??53 /ram/bytes`，匹配偏移为 0 和 4。离线仓库仍限八个包，AUR 配方审查和编译在电脑上完成。

电脑端指定 `csvquote-git`，板端的包名和命令名都是 `csvquote`。用 `linux /ram/bin/csvquote -q Q /ram/csv` 可以保护 Q 引号内的分隔符，对输出流使用 `-u` 可还原。只移植了 C 程序，未包含 `csvheader` 脚本。

`hexd` 可以查看文件或标准输入，`-p -w4` 指定纯文本格式和每行四字节。`minised` 会把替换结果写到标准输出，保留原文件。`linux /ram/bin/urlencode -f /ram/pm.conf` 会对配置文件进行百分号编码，`linux /ram/bin/xdump -w 4 /ram/pm.conf` 可查看原始字节。`grepcidr` 可筛选本地文本里的 IPv4 和 IPv6 地址。运行 `linux /ram/bin/ddate 29 2 2024` 可以把公历闰日换算成 Discordian 历日期。板上缺少可用的实时时钟，日期需要手动指定。电脑端的 `-Si BASE` 只查询元数据，不执行外部 PKGBUILD。

在仓库根目录运行 `python -B scripts/makepkg_xos.py xostext` 可将 [cat 和 head](docs/pacman.md#build-cat-and-head) 打包。安装后，`linux /ram/bin/cat /ram/pm.conf` 会执行软件包里的程序。`linux /ram/bin/head -n 1 /ram/pm.conf` 只读取第一行。`cat` 这个 Shell 内置命令仍然保留。

[本地安装示例](docs/pacman.md#local-transactions)支持受信任的 USTAR 包，可选单成员 gzip 压缩。原始归档和压缩包各自上限为 128 KiB。每个包包含一份 `.PKGINFO` 和 1 至 8 个 `bin/` 下的非空普通文件，文件内容合计最多 96 KiB。支持检查已安装的直接依赖，暂不支持联网下载、签名验证或远程软件源同步。关闭串口终端后，在仓库根目录运行以下命令，向 RAMFS 传输示例包。若目标文件已存在，传输程序会拒绝覆盖。

```
python -B scripts/pacman_demo.py
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/pm_deliver.elf -Arguments put
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach
```

若要试用 gzip 版，将传输命令中的 `pm_deliver.elf` 换成 `pm_deliver_gzip.elf`，安装路径换成 `/ram/local.pkg.tar.gz`。板上 pacman 负责解压和 CRC32 校验。`-Qk` 只检查登记的文件是否存在，`-Qqk` 只列出缺失项，发现缺失时返回 1。

用 [`pacman -Qkk`](docs/pacman.md#checking-installed-files) 核对安装时记录的大小、权限和内容校验值。`pacman -Qqkk` 只列出异常文件。新初始化的会话也能检查 pacman 自身和 `pm.conf`。旧记录缺少校验值时会报错，不会当作检查通过。此功能用于发现改动，不能验证软件包来源。

安装前可[直接查看归档](docs/pacman.md#inspecting-an-archive)。`pacman -Qp` 显示包名和版本，加 `i` 查看依赖、架构和大小，加 `l` 查看将要写入的路径。查询支持原始和 gzip 压缩的 ustar 包，不会安装文件或锁定软件包数据库。

在板端查看归档、安装、查询、执行和卸载。程序通过 Linux i386 系统调用读取机器类型，预期输出 `i386`。示例包归档留在 `/ram/local.pkg.tar`，卸载时只移除对应的程序与记录。

```
pacman -Qpil /ram/local.pkg.tar
pacman -U --noconfirm /ram/local.pkg.tar
pacman -Ql machine
pacman -Qk machine
pacman -Qkk machine
linux /ram/bin/machine -m
pacman -R --noconfirm machine
```

用 `python -B scripts/pacman_demo.py --chmod` 构建[数字模式 chmod 软件包](docs/pacman.md#changing-file-modes)。安装后可以对自己创建的 RAMFS 文件执行 `linux /ram/bin/chmod 600 /ram/example`。如果修改的是 pacman 管理的文件，`pacman -Qkk` 会报告权限变化。

[多文件安装示例](docs/pacman.md#installing-multiple-programs)将 `echo`、`id`、`uname` 和 `wc` 四个静态 Linux i386 程序打成一个 `xostools` 包。在未安装同名工具的会话中，使用 `python -B scripts/pacman_demo.py --tools` 构建，再用 `build/pm_tools_gzip.elf` 传输。板端执行 `pacman -U --noconfirm /ram/local.pkg.tar.gz` 安装，`pacman -Qk xostools` 检查文件，`linux /ram/bin/uname -m` 运行其中一个程序。`pacman -R --noconfirm xostools` 卸载前会核对全部文件的路径、大小、权限和内容校验值。任何一个被修改，都将阻止整包卸载。

[版本依赖示例](docs/pacman.md#checking-local-dependencies)把欢迎文字和读取它的 Linux i386 程序分成 `motd-data`、`motd` 两个包。板端执行 `pacman -T motd-data>=1.9`，版本满足时返回 0，缺少依赖时列出未满足的条件并返回 127。每个包可声明最多 8 项直接依赖。用 `-U` 安装单个归档时，需要先装好依赖。如果只卸载 `motd-data`，仍依赖它的程序会阻止卸载。

传入示例中的两个归档后，执行 `pacman -Up /ram/local.pkg.tar.gz /ram/local.pkg.tar` [预览本地安装顺序](docs/pacman.md#previewing-local-archives)。客户端按依赖顺序列出原路径，检查安装位置是否冲突，不获取数据库锁，也不写入文件。

确认计划后，运行 `pacman -U --noconfirm /ram/local.pkg.tar.gz /ram/local.pkg.tar` [一次安装多个本地软件包](docs/pacman.md#installing-several-local-archives)。即使程序写在前面，客户端也会先装数据包，再装程序。依赖只从已安装的软件包和本次指定的归档中查找。每次用 `-U` 升级时只接受一个新版归档。

用 `pacman -Rp motd-data motd` [预览卸载顺序](docs/pacman.md#previewing-a-removal)。程序依赖数据包，所以 `motd` 排在 `motd-data` 前面。预览会核对文件内容，不获取数据库锁，也不删除文件。用 `pacman -Rp --print-format=%n:%s motd` 可以查看安装后的实际字节数。

[一起卸载](docs/pacman.md#removing-several-packages)时可以用 `pacman -R --noconfirm motd-data motd`。客户端会先核对两个包的文件和安装记录，再先卸载程序，后卸载数据。如果还有其他程序需要这份数据，两个包都会保留。

想[顺带清理不再需要的依赖](docs/pacman.md#removing-unneeded-dependencies)，用 `pacman -Rsp motd` 预览，确认名单后执行 `pacman -Rs --noconfirm motd`。如果 `motd-data` 是自动安装的依赖，且没有其他程序需要它，就会随 `motd` 一起卸载。显式安装的软件包、其他程序需要的依赖和无关的孤立包不会自动加入。

[离线软件仓库](docs/pacman.md#offline-repository)使用 `/ram/repo` 下的受信任归档。`pacman -Sl` 列出仓库内的包和已安装状态。用 `pacman -Ss message` 搜索包名和描述，安装前可用 `pacman -Si motd` 查看依赖和解包后的文件总大小。首次安装时，只需执行 `pacman -S --noconfirm motd`，板上的 i386 客户端就会在同一事务中先安装缺少的 `motd-data`，再安装程序。后续安装失败时会尝试逆序回滚。仓库最多容纳 8 个归档，同名包只保留一个版本。

用 `pacman -Sp motd machine` [预览安装计划](docs/pacman.md#previewing-an-installation)。板上的客户端会按安装顺序列出本地归档，包括缺少的依赖。也可以执行 `pacman -Sp --print-format=%n-%v motd machine` 查看包名和版本。预览不获取数据库锁，也不安装文件。

要[一次安装多个程序](docs/pacman.md#installing-several-targets)，先将 `motd`、`motd-data` 和 `machine` 的归档放进离线仓库，再执行 `pacman -S --noconfirm motd machine`。客户端只获取一次数据库锁，每个归档读取一次，共享依赖只安装一次。加 `--needed` 可跳过同版本的包。指定包名升级时，每次只接受一个目标。

用 [`pacman -Qu`](docs/pacman.md#finding-offline-updates) 对比已安装版本和离线仓库中的新版本。`pacman -Qm` 列出仓库里没有同名归档的已安装包。`pacman -Qt` 列出没有其他已安装包依赖的包，手动安装的程序也会入选。可以组合使用 `-Qut`，加 `-q` 只显示名称。查询不会安装或卸载软件。

用 [`pacman -Qdt`](docs/pacman.md#installation-reasons) 查找标为依赖且不再被其他包需要的包。`-Qd` 列出所有标为依赖的包，`-Qe` 列出显式安装的包。旧记录没有这个字段，按显式安装处理。

按包名执行 `-S` 或按归档执行 `-U` 时加 [`--asdeps` 或 `--asexplicit`](docs/pacman.md#setting-the-installation-reason)，可以将本次实际安装或升级的所有包标为依赖或显式安装，包括自动拉取的新依赖。默认升级保留原来的安装原因。`--needed` 跳过的包始终保留原标记。

对已安装且有文件校验记录的包，可以用 `pacman -D --asdeps --noconfirm machine` 标为依赖，或用 `pacman -D --asexplicit --noconfirm machine` 标为显式安装。[修改安装原因](docs/pacman.md#changing-an-installed-packages-reason)只更新一条数据库记录，无需重装程序。实际改写需要支持 RAMFS `rename` 的内核。

要[一次升级多个已安装包](docs/pacman.md#offline-system-upgrade)，将新归档放进 `/ram/repo`，每个包名只放一个版本。先用 `pacman -Sup` 预览，再用 `pacman -Su --noconfirm` 执行。这样，即使 `motd` 要求特定版本的 `motd-data`，也能在同一笔事务中升级两者。客户端按升级后的版本组合检查依赖，保留每个包原有的安装原因。升级引入的[新依赖](docs/pacman.md#new-dependencies-during-upgrades)会从同一离线仓库递归补齐。`-Qu` 只列出有新版的已安装包，`-Sup` 还能看到将要新装的依赖。

[按包名升级](docs/pacman.md#upgrading-by-name)时，将新版归档放进离线仓库，每个包名只保留一个版本。先运行 `pacman -S --needed --noconfirm motd-data`，再运行 `pacman -S --needed --noconfirm motd`。每条命令只升级指定的包，遇到同版本直接跳过，拒绝降级。用 `pacman -Sp motd-data` 预览将随它一起安装的新依赖。若需要替换另一个已安装的包，先单独升级那个包，或用 `-Sup` 预览整体升级。实板测试用 `pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -AutoDeps -ByName`。

[从归档升级](docs/pacman.md#upgrading-a-local-package)使用 `pacman -U --noconfirm` 加同名高版本归档。客户端会先检查旧文件是否被修改、新版的依赖是否满足，以及升级会不会破坏依赖它的其他包。若写入失败，会尝试从内存恢复旧文件和数据库记录。运行 `pwsh -NoProfile -File tests/pacman_transaction_live.ps1 -Port COM4 -Upgrade` 可在已准备好默认配置的空闲板卡上，用独立的临时目录验证两次升级。

[昔涟主题桌面](docs/desktop.md)提供 80×30 文字界面、图形桌面和命令行。可选的 [1080p30 宽屏版](docs/desktop.md#wide-desktop)使用独立的 320×180 索引色显存，放大 6 倍铺满屏幕。其他 C2 配置仍使用 160×120 RGB332。用 `-Attach -Desktop Menu` 连接，通过电脑键盘和 USB 串口操作。Tab 键可在 TUI 和 GUI 之间切换，保留选中的文件、阅读位置和内存便笺。宽屏界面借鉴 KDE Plasma 的布局，左下角可打开启动菜单，底栏有固定应用按钮和 RAMFS 状态区。串口镜像支持拖动标题栏、点击文件和滚轮翻页。阅读时按 F2 切到便笺、F3 切到系统信息，再按 F1 可回到原目录、选中行和预览页。任务栏中 Files 下方的蓝线表示可以恢复之前的阅读位置。宽屏版打开应用后，按 F4 或点击任务栏最右侧的按钮可显示桌面。再按一次即可恢复窗口位置、文件选中行和预览页。

按 F5 或点击顶栏 Cyrene 打开[应用切换器](docs/desktop.md#switching-tasks)。三张卡片显示文件阅读位置、便笺状态和内存盘用量。用方向键、滚轮或 F5 切换选中项，回车确认，Esc 取消。在宽屏 USB 镜像窗口中，按住 Ctrl 并按 Tab 可依次预览卡片，配合 Shift 可反向切换。松开 Ctrl 选中，按 Esc 取消。早期宽屏内核的切换条只在电脑端镜像中显示，切回文件管理器时可能回到存储设备列表。切换到其他应用后，按 F5 再按回车可回到上一个应用。按 F6 或双击标题栏，可最大化或还原当前窗口。

在支持显示桌面的宽屏 USB 镜像中，点击当前任务按钮即可隐藏窗口，左右分屏会一起隐藏。再点一次带薄荷绿色短线的按钮，可以恢复原来的布局和阅读位置。点击其他任务仍可直接切换。

在宽屏 USB 镜像中，**Ctrl+1**、**Ctrl+2**、**Ctrl+3** 分别切到文件、便笺和系统信息。使用固定任务栏时，再按当前窗口的快捷键可显示桌面，松键后再按一次即可还原。早期伸缩式任务栏只支持切换应用。

把指针移到任务栏的 Files、Notes 或 System 按钮上，向下滚动即可从当前窗口切到下一个，向上滚动可反向切换。滚轮会跳过 Shell，避免误退出桌面。文件列表和预览区域仍可正常滚动。

在新版宽屏 USB 镜像中，右击当前窗口的标题栏或按 **Alt+F3** 可以打开[窗口菜单](docs/desktop.md#window-menu)。菜单会根据窗口状态显示最大化、还原、左右贴靠、取消贴靠或显示桌面。用鼠标选择，或按上下方向键再回车。按 Esc 或点菜单外部可以取消。

新版宽屏 USB 镜像支持 [Ctrl+Shift 加方向键](docs/desktop.md#placing-windows-with-the-keyboard)。左、右键分别贴靠左右半屏，上键最大化，下键逐级还原。从半屏最大化后，按一次下键回到半屏，松开再按可恢复原来的浮窗位置。拖动浮窗标题栏，或按住 **Alt** 用鼠标左键从浮窗内部拖动。靠近顶部可预览最大化，靠近左右边缘可预览分屏。松开鼠标应用布局，按 Esc 或移出焦点可取消。文件管理器最大化后每页显示 8 行及文件大小，预览支持双页并排阅读。

在文件管理器按 F7 贴靠左侧，按 F2 切到便笺后按 F8 贴靠右侧，即可[边读文件边记笔记](docs/desktop.md#working-side-by-side)。串口镜像也支持把标题栏拖到屏幕两边。点击另一侧可切换焦点，再按同侧快捷键可还原窗口。系统仍为单任务，未聚焦的一侧显示缓存画面。在宽屏 USB 镜像中，用 **Alt+左方向键** 和 **Alt+右方向键** 聚焦对应的分屏窗口。按 **Ctrl+D** 显示桌面，再按一次恢复原布局。

[紧凑任务栏](docs/desktop.md#compact-hd-panel) 在 1080p 输出下高 60 像素，任务栏、启动菜单、应用列表和任务切换器的图标统一为 24×24 像素。任务栏按钮仍保留 60×54 像素的点击区域。USB 镜像下在文件管理器中按 **Alt+Up** 退出预览或返回上级目录，按 **Ctrl+R** 刷新目录。

在宽屏 USB 镜像中，按 **Alt+F2** 就可以直接输入应用名称。用左右键、Home、End 或鼠标点击定位光标，按 Backspace 或 Delete 删除光标两边的字符。等待应用列表时会保留光标位置。按 **Ctrl+A** 全选，按住 Shift 移动光标或单击可选中部分文字。应用列表打开后，按 **Ctrl+C** 复制选中文字到电脑剪贴板，按 **Ctrl+X** 剪切，剪切可一步撤销。用 **Ctrl+V** 在草稿中插入或替换文字。遇到非法字符或总长超过 22 个字符时，粘贴整段取消。按 **Ctrl+Z** 撤销，按 **Ctrl+Shift+Z** 或 **Ctrl+Y** 重做。用 **Ctrl+左/右方向键** 按片段移动，按住 **Shift** 可扩展选区。在搜索框里拖动可选取文字，按住 Shift 拖动可以从原来的起点扩选，双击后拖动可选中整段字母数字或分隔符。用 **Ctrl+Backspace** 或 **Ctrl+Delete** 按名称片段删除。当前草稿最多保留 32 步编辑记录。按 **Enter** 提交筛选，按 **Esc** 放弃草稿。启动程序仍需查看确认卡并按 **F10**。

按 F9 打开[应用启动器](docs/desktop.md#finding-and-launching-applications)，按 F11 搜索内置应用和 `/ram/bin` 下的可执行文件。搜索忽略英文字母大小写，依次显示名称完全匹配、开头匹配和其他包含关键词的结果，同组保留原顺序，绿色下划线标出匹配位置。新版宽屏 USB 镜像也可用 **Ctrl+空格** 打开或收起启动器，在应用列表里直接输入名称，按回车筛选，再按一次回车选择结果。输入时按 Esc 放弃编辑，退格删字，提交空白搜索可清除筛选。列表内字母和数字用于搜索，用方向键或滚轮浏览结果。宽屏列表中，Home 和 End 选中首项和末项，Page Up 和 Page Down 每次移动四项，到头即停。跳转保留筛选条件，不会启动程序。按 **Insert** 可[收藏或取消收藏](docs/desktop.md#launcher-favorites)选中项，最多收藏 8 个应用。搜索框为空时，带金色星标的收藏排在前面。收藏保存在本次系统会话中，重启后清除。

在宽屏应用列表按 **Tab** 或在 USB 镜像中点击金色 **Pinned** 计数，只查看收藏。再按一次 **Tab** 或点 **Tab All** 回到全部应用。切换时保留搜索条件，取消最后一个可见收藏后，返回全部应用仍可定位到刚取消的项目。

要调整收藏顺序，在收藏视图清空搜索框，按 **Ctrl+Up** 或 **Ctrl+Down**，也可以点击宽屏镜像右侧的 **Up** 或 **Down**。每次移动一行，选中项跟着应用走。全部应用视图会同步显示本次会话的收藏顺序。

![i386 桌面仅显示收藏的 Notes 和 uname](docs/display/launcher-pinned.png)

在应用列表按 **Ctrl+R** 或点宽屏镜像工具栏的 **Ctrl+R Recent**，查看[最近使用的应用](docs/desktop.md#recent-applications)。启动器按打开时间保留最近 8 项。只预览、取消确认或加载失败不会记入。再次按 **Ctrl+R** 返回全部应用。记录在重启后清空。也可以在最近使用列表按 **Delete**，再按 **Y** 清除全部记录，包括当前搜索隐藏的项。按 **Esc** 取消。收藏和文件不受影响。

![i386 桌面启动器中的最近使用列表](docs/display/launcher-recent.png)

**Ctrl+F** 和 F11 仍可打开搜索对话框。如果输入法占用了 Ctrl+空格，仍可用 F9。选择 `motd`，核对路径后按 F10 运行，或按 Esc 取消。新版宽屏[启动确认框](docs/desktop.md#program-arguments)支持按 F11 或点击 Args 输入本次运行的参数，例如给 `urlencode` 填入 `-f /ram/pm.conf`。在宽屏 USB 镜像的确认框里按 Ctrl+V，可以把符合格式的剪贴板文本填入编辑窗口。按 Ctrl+↑ 可以调出当前镜像会话里同名程序最近一次确认的参数，最多记住 8 个程序。提交空白可忘记该程序的参数。确认后仍须按 F10 或点击 Run 才会启动。最多 7 个单词、共 30 个 ASCII 字符。输入有误时运行按钮会锁定，改正或清空后才能继续。最近使用列表只记录程序名。程序结束后，宽屏桌面会显示输出和退出码。按 Enter 回到之前的窗口，按 F12 可重看上次的输出，不会再次运行程序。

[三槽启动配置](docs/hd_boot.md)优先从 Flash 的 C 槽启动，也可从 SD 卡的 `XOSHD.BIN` 启动。保留旧 A、B 槽和原有的 `XOSBOOT.BIN`。

当完整 XOS1 文件超过 128 KiB 时，[HD 构建脚本](scripts/build_hd.ps1)自动用 LZ4 压缩 C 槽副本。SD 卡上的 `XOSHD.BIN` 仍使用原始格式。内核有效载荷上限为 192 KiB，BSS 结束地址不得超过 0x40000。压缩后的 C 槽文件连同头部仍需装进 128 KiB，启动压缩镜像需要配套的新版 HD 引导程序。运行中的 `sdboot` 使用 0x100000 暂存候选镜像，读取或校验失败会保留 RAMFS，成功启动新内核后内存盘会重置。

![昔涟宽屏桌面，内核绘制缓存经 FPGA RTL 回放](docs/display/cyrene-wide.png)

在已运行桌面内核的板子上，可以通过交互式 PowerShell 查看 C2 显存或宽屏桌面的内核绘制缓存。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Mirror
```

[串口预览窗口](docs/desktop.md#usb-display-without-a-monitor)使用本机 Python、Tk 和配套的 Xilian-32 硬件源码。每次操作后读取一帧，读取期间会忽略重复按键。接 HDMI 显示器时可把 `-Mirror` 换成 `-Desktop Menu`，只传按键。选择 Shell 或按 Q 回到当前串口命令行，输入 `ui`、`tui` 或 `gui` 可以再打开桌面。

![昔涟主题图形界面，从 Tang Nano 20K 帧缓冲读回并经 RTL 回放](docs/display/cyrene-gui.png)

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
| screen info | 查看[屏幕控制台与帧缓冲](#屏幕控制台与帧缓冲) |
| sdboot | 从受信任的 SD 内核启动，替换当前 RAM 会话 |
| sd | 验证扇区零并显示 FAT32 分区、起始 LBA 和扇区数 |
| xenv save 0001 | 在完整 Tang 内核中保存新的 [AUR 开发环境快照](docs/xenv.md) |
| xenv load 0001 | 从 SD 卡恢复快照，保留已有文件 |
| save /ram/note NOTE.TXT | 使用支持写入的 FPGA 构建在兼容 SD 卡上创建新文件 |
| mounts | 显示固定挂载路径和访问模式 |
| mkdir /ram/docs | 创建易失性目录 |
| write /ram/note hello | 创建或替换 RAM 文件 |
| append /ram/note ! | 追加文本，若文件不存在则创建 |
| cp /sd/HELLO.ELF /ram/hello | 复制到新 RAM 文件 |
| rm /ram/note | 删除 RAM 文件 |
| rmdir /ram/docs | 删除空 RAM 目录 |
| xpm -Ss | 列出内置软件包，可附加区分大小写的关键词 |
| xpm -S wc | 将字数统计程序安装到 /ram/bin |
| xpm -Q | 查询已安装的程序和版本 |
| xpm -R wc | 卸载由 XPM 管理的 wc |
| pwd | 查看当前目录，初始为 /sd |
| cd /ram | 切换到内存盘。单独输入 cd 回到 /ram，cd - 返回上次目录 |
| ls | 列出当前目录 |
| ls /DOCS | 列出目录，显示文件大小（字节）和可用的短别名 |
| cat /DOCS/README.TXT | 打印文件中的文本 |
| run :demo World | 加载并调用捆绑的 ELF32 演示程序 |
| run :libc | 运行捆绑的 C main、堆和 printf 示例 |
| run :libc / | 使用 readdir 枚举最多 128 个目录项 |
| run :libc /TEST.TXT | 显示大小和读取位置，回退以验证首字节并报告结束偏移 |
| linux PATH [ARGS] | 以 Linux i386 初始栈启动受信任的静态 ELF32 |
| linux :memory /ram | 检查匿名页、向量 I/O 和进程信息 |
| linux :files /ram | 在 RAMFS 上检查 Linux 文件描述符和目录记录 |
| linux :files /sd/XOSTEST.TXT readonly | 只读检查卡上已有文件，不显示内容 |
| linux :abi alpha "two words" | 在板上检查启动栈、寄存器、错误码和退出状态 |
| run :idt | 在可编程 IDT 位流上检查中断门、陷阱门、嵌套和系统调用 |
| run :int80 | 用 INT 80h 检查寄存器、错误码、堆和退出路径，预期退出码为 42 |
| run :sys | 检查堆、输出和错误返回，然后故意以 42 退出 |
| run :sys - | 从标准输入读取一行并回显 |
| run :sys /TEST.TXT | 检查独立文件偏移、关闭和描述符重用，不打印文件数据 |
| run /HELLO.ELF World | 从 FAT32 加载可执行文件并返回 shell |
| put TEXT | 替换易失性 RAM 备注（最多 59 个字符） |
| get | 显示备注 |
| halt | 返回 ROM 加载器并关闭终端 |

每个 SD 命令重新挂载第一个可用的 FAT32 主分区（MBR 类型 0x0B 或 0x0C），或直接位于 LBA 0 的 FAT32 卷。使用具有 512 字节扇区的 SDHC/SDXC 卡。不支持 GPT、扩展分区、exFAT 和 NTFS。路径从根目录开始。路径中的空格是字面量，没有周围引号。如果长名称不适合，请使用短别名。非 ASCII 字符显示为问号。输出规范化换行符并替换控制字节（制表符除外）。控制台每条命令最多显示 128 个条目或 8192 字节的文件数据。对于列表和文本显示，256 扇区读取预算限制了对损坏介质的操作。预算超支会报告读取错误。

## 屏幕控制台与帧缓冲

使用支持 [C2 视频端口的 Xilian-32 位流](https://github.com/linbufan-create/xilian32/blob/feat/video-console/docs/video.md)。USB 串口负责输入，HDMI 接口输出兼容 DVI 的 720×480 视频，画布为居中的 640×480。执行 `screen info` 查看驱动状态。无视频位流仍可使用串口，旧视频位流保留 COM1 镜像，每次写入时刷新整帧。

| 命令 | 用途 |
| --- | --- |
| `screen demo` | 显示 16 色色卡和编号 |
| `clear` | 返回文本模式，按当前颜色清屏并将光标归位 |
| `cursor 4 12` | 将下一条提示符定位到第 4 列、第 12 行，列范围 0–79，行范围 0–29 |
| `color 14 0` | 设置后续字符的前景和背景色，默认值为 `color 7 0` |
| `fb demo` | 显示 RGB332 彩条与棋盘格，输入 `fb text` 返回文本 |
| `run :fb` 后输入 `fb show` | 运行[原生 C 绘图示例](apps/fbdemo.c)，再次显示保留的图案 |
| `linux :fb` | 在支持 INT 80h 和 C2 的位流上运行 [i386 设备测试](tests/linux_fb.c) |
| `screen test`、`fb test` | 改写对应画面，从 FPGA 回读字符、属性或像素进行自检 |

[控制台](kernel/console.c)独立驱动 80×30 个 ASCII 字符单元。命令输入只在屏幕本地回显，标准输出和错误输出同时送往串口。以 O_WRONLY 打开 `/dev/console` 可只写屏幕。支持 CR、LF、退格、制表、换页，以及 CSI H/f（行列从 1 开始）、A/B/C/D、2J、K、?25h/l 和基本 16 色 SGR。C 字符串 `"\033[2J\033[3;5H\033[96mHello\033[0m"` 会清屏、定位并显示亮青色文字。前台程序退出时恢复文本模式、光标显示和进入应用前的 Shell 配色。当前没有本地键盘输入。

两个平台都提供[字符设备](kernel/devfs.c) `/dev/null`、`/dev/zero` 和 `/dev/full`。从 `null` 读取会立即到达文件尾，从 `zero` 和 `full` 读取会得到零字节序列。写入 `null` 和 `zero` 会丢弃数据，写入 `full` 返回 ENOSPC。

显示设备禁止创建、截断和追加。`/dev/fb0` 是可定位的字符设备，160×120，每行 160 字节，共 19,200 字节。左上角为原点，偏移为 `160*y+x`，位 7:5、4:2、1:0 分别表示红、绿、蓝。写入后切换到图形模式。读取使用所有打开实例共享的内核缓存。首次更新初始化整帧，C2 后续只传输修改区间。读写跨过末尾时只传输剩余字节，在末尾读取返回 0，非空写入返回 ENOSPC。越界定位失败。单缓冲更新可能出现撕裂，绕过驱动写端口会导致缓存失配。

通过 ioctl 54 支持 [Linux fbdev](https://docs.kernel.org/fb/api.html) 的两项只读查询，[结构体](apps/fb.h)采用 i386 布局。暂不支持文件 mmap、设置分辨率、平移或直接访问物理显存。不支持的请求返回 ENOTTY。无视频硬件时打开设备返回 ENODEV。

```powershell
pwsh -NoProfile -File tests/display.ps1
pwsh -NoProfile -File tests/display_board.ps1 -Port COM4
```

第一项使用主机模拟端口。第二项连接已运行新内核的板子，替换测试画面并保留运行状态。旧版视频位流加 `-Legacy`。C2 帧缓冲自检会写入随地址变化的图案，逐字节核对 FPGA 中的 19,200 字节，再检查末尾短写和越界保护。接口信号、同步及实际颜色需要接显示器确认。

### 不接显示器查看显存

关闭其他占用 COM4 的终端。下面的命令会在板上运行示例，再回读对应的显存。

```powershell
pwsh -NoProfile -File scripts/capture.ps1 -Port COM4 -Plane Text -Demo -Render
pwsh -NoProfile -File scripts/capture.ps1 -Port COM4 -Plane Pixels -Demo -Render
```

[采集脚本](scripts/capture.ps1)通过串口执行 `screen dump` 或 `fb dump`，校验长度、行数及校验和，将原始字节保存到 `build/` 下的新目录。文本为 2,400 组字符与属性，图像为 RGB332。省略 `-Demo` 时直接读取已有内容，文本中会包含串口提示符和命令回显。图形显存需要先初始化。省略 `-Render` 时无需仿真器或图像转换工具。

指定 `-Render` 后，[Xilian-32](https://github.com/linbufan-create/xilian32/tree/feat/video-console) 的 Verilator 测试台通过视频端口回放这些数据，由 FFmpeg 将 720×480 的 PPM 转为 PNG。硬件仓库不在默认目录时用 `-Hardware` 指定。下面是实板显存经 RTL 回放的结果，回放隐藏闪烁光标，未经过 HDMI 采集。

![文本显存回放](docs/display/text.png)
![RGB332 显存回放](docs/display/pixels.png)

## 虚拟文件系统和 RAMFS

[VFS](kernel/vfs.c) 拥有四个共享描述符（3 到 6）、访问模式、文件位置和到[三个后端](kernel/vfs.h)的分派。Shell 命令、ELF 加载器和程序系统调用使用相同的接口。使用 `mounts` 显示固定路由。`sd` 命令探测卡是否存在。

| 路径 | 存储 | 生命周期 |
| --- | --- | --- |
| /dev | [设备文件](kernel/devfs.c)，按硬件能力提供 | 当前内核运行期间 |
| /ram | [RAMFS](kernel/ramfs.c)，无卡时读写 | 直到内核重启 |
| /sd | [FAT32](kernel/fs.c)，只读 | 物理 microSD |
| / | FAT32 根的传统别名 | 物理 microSD |

绝对挂载名称匹配完整组件，区分大小写。根枚举保留 SD 内容。使用 `ls /ram` 查看易失性文件。使用 `/sd/ram` 或 `/sd/dev` 访问 SD 卡上的同名目录。[命令行](docs/shell.md)从 `/sd` 开始，按当前目录解析相对路径，包括 `cp` 的两端、`save` 的源文件、`run` 和 `linux` 的程序路径。Linux 程序继承独立的工作目录副本。原生程序的文件调用保留原有规则，无前缀路径仍访问 SD 卡。RAMFS 接受嵌套目录和区分大小写的可打印 ASCII 名称，每个组件最多 63 字节，排除斜杠、反斜杠、点和点点组件。命令行仍有 63 字节总限制。对于 write、append 和 cp，第一个路径在第一个空格处结束。文本存储时不添加换行符。

```text
cd /ram
linux :cwd /ram
pwd
mkdir work
write work/note Xilian
append /ram/work/note OS
cat /ram/work/note
run :libc /ram/work/note
rm /ram/work/note
rmdir /ram/work
```

卡上有受信任的 HELLO.ELF 时，尝试 `cp /sd/HELLO.ELF /ram/demo` 和 `run /ram/demo World`。复制需要新目标，出错时删除不完整的副本。应用程序也可以在 /ram 中创建文件，退出，并将它们留给 shell 或下一个程序。关闭打开的文件会释放其描述符。删除打开的对象返回 EBUSY。非空目录返回 ENOTEMPTY。

完整内核每 16 个块组成一组，所有文件共用一张二级索引表。即使 63 个文件都只占用一部分索引组，也有足够的索引可用。C2 恢复版保留直接索引，节省压缩镜像空间。

640 KiB 数据池使用 160 个 4096 字节的块，位于 [0x60000, 0x100000)，在 ELF 暂存和应用区之间。内核 BSS 保存 63 个文件和目录的元数据，加上挂载根。空文件不消耗块。超出 EOF 的写入用零填充间隙。每次写入在分配前检查总空间，因此 ENOSPC 保留该调用的文件和光标。之前成功的截断或写入是独立的。没有所有权检查或权限，除了挂载策略和描述符模式。只运行受信任的应用程序。

## ELF32 应用程序

在运行完整版内核的开发板上，可以[通过 USB 串口直接运行可信的 Linux i386 ELF](docs/uart_elf.md)。先断开占用串口的终端。无需安装文件或重启内核。

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi
pwsh -NoProfile -File scripts/run_elf.ps1 -Port COM4 -File build/ABI.ELF -Arguments 'alpha "two words"'
```

这个探针预期返回 37。当前支持 Linux i386 ABI 和指令集的一个子集，限符合内存布局的静态程序。上传脚本只支持无需交互输入的程序。

只运行受信任的代码。应用程序与内核共享 SDRAM 和硬件访问。应用程序可以使用原有调用门，也可以在配套位流和内核上使用 `int 0x80`。XilianOS 的程序入口和文件结构有自己的约定，一般的 Linux 二进制程序仍需移植。没有进程隔离或超时。故障或 HLT 返回 ROM，挂起的应用可能需要板复位。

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
- [加载器](kernel/elf32.c)接受小端 i386 ET_EXEC，最大 3 MiB，16 个程序头。它在复制任何段之前验证有序、非重叠的 PT_LOAD 范围和文件支持的可执行入口。它在每次启动时清除 BSS。Linux 入口还接受[静态 PIE](docs/uart_elf.md#static-pie)。完整版和 PC 版会先验证 `R_386_RELATIVE` 表，再由程序自己的启动代码完成相对重定位。C2 精简启动版只接受无需重定位的静态 PIE。[PC 版](docs/grub_pc.md#static-musl)和[启用 GS 扩展的紧凑核](docs/uart_elf.md#compact-static-tls)可为 Linux ET_EXEC 加载静态 TLS 模板。两个平台均不加载动态解释器。
- 内核在 0x40000 之前结束。不超过 128 KiB 的文件暂存在 0x40000..0x5ffff。更大的文件临时放在应用区高端，加载段和 BSS 必须全部位于暂存文件下方。应用区域是 [0x100000, 0x780000)，原生 `run` 的堆栈从 0x7eff00 向下增长。接下来的 256 字节保存原生 argv 和参数字符串。内核保留顶部 64 KiB。这些是约定，不是硬件保护。打开 FAT 文件后，按 ELF 大小向上取整，每 512 字节最多分配两次扇区读取。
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

### Linux i386 静态程序入口

`run` 保留原生 cdecl 入口和 XilianOS API。`linux PATH [ARGS]` 以 16 字节对齐的 ESP 直接跳转到 ELF 入口，EDX 和 EBP 初值为 0。入口栈上没有返回地址。只对使用配套 INT 80h 位流的受信任程序启用此路径。程序必须使用 `exit` 或 `exit_group` 退出。

```text
linux :abi
linux :abi alpha "two words"
linux /sd/ABI.ELF alpha "two words"
```

前两条使用[内置的独立 ELF](tests/linux_entry.s)，预期输出 `i386 stack envp auxv regs errno OK` 和 `Exit 37`。`linux :abi wrong` 故意传入错误参数，预期 `Exit 11`。第三条要求卡上已有相应文件。以 `pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi` 生成 `build/ABI.ELF`，也可以用 `-Source` 和 `-Output` 指定自带 `_start` 的无运行库源码和目标文件。

[初始栈](kernel/linux_stack.c)位于应用栈顶部的 4 KiB 页。ESP 依次指向 argc、argv 指针数组和空指针、envp 指针数组和空指针、auxv 键值对及 AT_NULL。从开发板的 shell 启动时，包含程序名在内最多 8 个参数。默认环境为 `PATH=/ram:/sd`、`HOME=/`、`LANG=C`。auxv 提供映射后的程序头地址、大小、数量、页大小、入口、平台、执行路径及本地身份等信息。没有可用熵源，暂不提供 AT_RANDOM。

完整内核支持 [execve](docs/execve.md)。运行中的 Linux 程序可以用 RAMFS 里的另一个可执行文件替换自身，成功后直接进入新程序的入口。调用者最多可传入 16 个参数和 16 条环境字符串，连同路径、指针和 auxv 一起放入 4 KiB 初始栈页。PID、当前目录、umask 和共享文件偏移保持不变。

完整内核的 [fork 和 wait](docs/fork.md) 支持一个前台父进程和一个子进程。子进程先运行。`sched_yield`、阻塞等待和管道读写可以让另一方继续执行。父进程可用 `WNOHANG` 查询子进程是否退出。没有定时抢占，父进程先退出时会结束整个前台任务组。[spawn 示例](apps/tools/spawn.c)展示了如何等待一个 RAMFS 程序。

[管道程序](docs/pipes.md)用 `pipe2`、`fork`、`dup2` 和 `execve` 连接两个程序。默认先检查生产者是否正常结束，输出上限为 4096 字节。在 `/ram/bin` 下可以给它传入 `-s cat /ram/rows | minised -n 600p`，用同一个 4 KiB 缓冲区反复传输，读取长文件的第 600 行。流式模式返回消费者的退出码。两个进程的映像、堆和私有映射按页计，合计最多 1144 KiB 才能切换。没有可唤醒的对端时，阻塞请求返回 `-EAGAIN`。

[实验性动态链接](docs/dynamic.md)支持一个同目录共享库。安装 `xosdyn` 后，运行 `linux /ram/bin/ld-xos /ram/bin/dyn 7`，用户态解释器会加载 `libsum.so`，程序输出 `dynamic 42`。内核仍拒绝直接启动要求 `PT_INTERP` 的程序，普通 glibc 动态程序暂不支持。

直接加载的程序须为小端 i386 静态 ET_EXEC 或受支持的静态 PIE，计入基址后的所有加载段都要落在 `[0x100000, 0x780000)` 内，完整程序头表须由一个 PT_LOAD 的文件数据覆盖。父子进程同时存在期间，任一方装入的新映像不能越过 `0x400000`。所有进程仍共用物理地址空间。默认紧凑核拒绝 PT_TLS。可选 `-GsTls` 配置为每个进程保存一个 GS 基址，使用 `set_thread_area` 和 `get_thread_area` 管理。Linux 模式通过 `int 0x80` 使用六个参数寄存器，返回原始负错误码，`brk` 保留原始断点返回约定。退出状态取低 8 位。未实现的系统调用返回 `-ENOSYS`。原生程序保留已有的文件结构和带符号退出值。

### Linux i386 内存、向量 I/O 与进程信息

运行 `linux :memory /ram` 启动[独立 ELF 测试](tests/linux_memory.c)。程序以排他方式创建 `/ram/stage3`，打开后立即删除目录项。如有同名文件，测试会停止并保留原文件。成功时输出 `i386 memory OK` 和 `Exit 0`。要测试串口输入，运行 `linux :memory /ram input`，在 stdin 提示后输入 `abc` 并回车。

| i386 编号 | 调用 | XilianOS 行为 |
|---|---|---|
| 2 | fork | 子进程先运行，可协作切换。需要空闲的 2 MiB 快照区 |
| 7、114 | waitpid、wait4 | 回收正常退出的子进程。wait4 的 rusage 参数必须为空 |
| 11 | execve | 完整内核可替换当前程序。C2 恢复版返回 -ENOSYS |
| 42、331 | pipe、pipe2 | 完整内核提供一条 4096 字节的匿名管道，支持 O_CLOEXEC 和 O_NONBLOCK |
| 82, 142 | select, _newselect | 完整内核支持每组 32 位的描述符集合 |
| 158 | sched_yield | 完整内核可切换到能继续执行的另一个进程 |
| 168, 308, 309, 413, 414 | poll、pselect6、ppoll 及 time64 版本 | 完整内核支持[就绪查询和协作等待](docs/poll.md)。暂不支持定时休眠和临时信号掩码 |
| 90、192 | mmap、mmap2 | 完整内核可为普通文件建立[私有映射](docs/filemap.md)。旧接口的参数块使用字节偏移，mmap2 使用 4 KiB 页偏移 |
| 192 | mmap2 | 各配置均支持私有匿名读写内存。使用 prot 3、flags 0x22、fd -1、页偏移 0 |
| 163 | mremap | 完整内核支持[私有匿名映射缩放](docs/filemap.md#resize-an-anonymous-mapping)，设置 MREMAP_MAYMOVE 后可迁移到新地址 |
| 91 | munmap | 起始地址须按页对齐，长度非零并向上取整到 4 KiB。释放中间页会保留两侧数据 |
| 180、181 | pread64、pwrite64 | 按指定的 64 位字节偏移读写，不移动共享文件位置 |
| 145, 146 | readv, writev | 最多 1024 组 i386 地址与长度。跳过空缓冲区，遇到短传输停止，后续出错时返回已传输的字节数 |
| 20, 64, 224 | getpid, getppid, gettid | 初始进程号为 1，父进程号为 0。子进程号从 2 开始。TID 与 PID 相同 |
| 258 | set_tid_address | 返回当前 TID，没有共享地址空间的其他任务及退出唤醒 |
| 243, 244 | set_thread_area, get_thread_area | PC 版有三个 i386 GDT 槽位，启用 GS 的紧凑核有一个槽位 |
| 65, 132, 147 | getpgrp, getpgid, getsid | 进程组和会话号为 1。PID 参数接受 0、1 和回收前的子进程号 |
| 24, 47, 49, 50, 199-202 | getuid, getgid, geteuid, getegid 及其 32 位版本 | 均返回 1000，与 auxv 和文件记录一致 |
| 122 | uname | 返回 6 个各占 65 字节的字段，系统名为 XilianOS，机器类型为 i386 |
| 76, 191, 340 | getrlimit, ugetrlimit, prlimit64 | 只读查询本任务的栈上限 448 KiB、描述符上限 32 和地址空间上限 0x6f0000 字节 |

[页分配器](kernel/linux_memory.c)使用堆顶与 0x780000 之间的物理 SDRAM。优先尝试按页对齐的建议地址，找不到时从高地址向下搜索。每次分配都会清零。若 `brk` 与映射冲突，返回原堆顶。连续页不足返回 -ENOMEM。私有文件映射在创建时复制 RAMFS 或 FAT32 文件内容，不移动共享文件位置。关闭或删除原文件后映射仍有效，修改不会写回文件。末页文件结尾后补零，超出文件整页的请求会被拒绝。完整内核可用 `MAP_FIXED_NOREPLACE` 请求指定页地址，发生冲突时返回 `-EEXIST` 并保留原有数据。匿名映射扩容时新页清零，迁移失败会保留原映射。暂不支持共享映射、MAP_FIXED 和修改保护属性。每次启动 Linux 程序都会重置映射表。内核会检查系统调用缓冲区是否跨入已释放的页，当前精简核无法拦截程序直接访问已释放地址的机器指令。

[系统调用分发器](kernel/syscall.c)先复制 iovec 表，再向目标缓冲区写入数据，允许目标覆盖后续描述符。总长度超过 INT32_MAX 返回 -EINVAL。串口读取最多取一行。向量调用与普通读写共用文件偏移，dup 得到的描述符也共享偏移。SD 文件保持只读。

使用 GCC 运行 `pwsh -NoProfile -File tests/maps.ps1` 检查内存耗尽、空洞、堆冲突及重用。下方 `-LinuxProbe` 测试在 WSL Ubuntu 和 FPGA 上执行同一份 MEMORY.ELF，板上另测固定资源上限、跨程序页面重用和串口输入。该程序无需 Linux libc。

### Linux i386 文件系统接口

`linux` 使用[文件 ABI 适配层](kernel/linux_fs.c)，`run` 保留原生结构和文件描述符规则。下表中的编号来自 [Linux i386 系统调用表](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)。

| 系统调用号 | 接口 | 行为 |
| --- | --- | --- |
| 3、4、5、6 | read、write、open、close | 每次启动恢复标准输入输出，打开文件时优先使用最低空闲编号 |
| 19、140 | lseek、_llseek | 常规文件支持 SET、CUR、END，_llseek 写回 8 字节结果。位置仍限 0 至 INT32_MAX |
| 38 | rename | 在 /ram 内移动或原子替换普通文件，保留源文件的 inode，暂不支持移动目录 |
| 15、94、306 | chmod、fchmod、fchmodat | 按路径或描述符修改 RAMFS 文件与目录权限 |
| 39、60 | mkdir、umask | 创建 RAMFS 目录，或设置当前程序的创建掩码并返回旧值 |
| 295、296 | openat、mkdirat | 相对目录描述符打开文件或创建目录。新建 RAMFS 对象会应用创建掩码 |
| 300 | fstatat64 | 96 字节状态记录，支持 AT_SYMLINK_NOFOLLOW 和显式空字符串的 AT_EMPTY_PATH |
| 301、302 | unlinkat、renameat | 用 AT_REMOVEDIR 删除目录。改名时可在 /ram 内分别指定源目录与目标目录 |
| 106、107、108 | stat、lstat、fstat | 64 字节 i386 结构。当前无符号链接，lstat 与 stat 相同 |
| 195、196、197 | stat64、lstat64、fstat64 | 96 字节 i386 结构，包含宽文件大小和 inode 字段 |
| 33、307、439 | access、faccessat、faccessat2 | 检查文件是否存在，以及所有者的读、写和执行权限 |
| 12、133、183 | chdir、fchdir、getcwd | Linux 程序可切换工作目录，返回长度包含末尾的 NUL |
| 141、220 | getdents、getdents64 | 按 4 或 8 字节对齐的变长记录，包含点目录、类型和下一项位置 |
| 41、63、330 | dup、dup2、dup3 | 复制的描述符共享偏移和追加状态。独立 open 各有偏移 |
| 54 | ioctl | /dev/fb0 支持 FBIOGET_VSCREENINFO 和 FBIOGET_FSCREENINFO |
| 55、221 | fcntl、fcntl64 | 支持 F_DUPFD、F_DUPFD_CLOEXEC、F_GETFD、F_SETFD、F_GETFL 和 F_SETFL 的追加标志 |

每个程序有 32 个描述符编号，底层同时容纳 4 个独立打开的文件或目录。execve 成功时只关闭带 CLOEXEC 标记的描述符，失败时所有描述符保留。RAMFS 文件被 unlink 或被改名操作替换后，仍可通过已有描述符读写原文件，最后一个打开实例关闭时回收数据。跨挂载点改名返回 `-EXDEV`。SD 挂载仍只读，Linux 程序不能通过这些调用写卡。

目录缓冲区装不下下一项时保留该项。若连首项也放不下，返回 `-EINVAL`。可用 `lseek(fd, 0, SEEK_SET)` 回到开头，也可恢复先前返回的目录位置。目录变化后位置不保证稳定。元数据使用合成设备号和用户身份，时间字段为零。FAT inode 由路径生成，别名可能不同，哈希也可能碰撞。模式位仅供报告，没有多用户权限隔离。

[定位读写](tests/linux_positioned.c)使用 ESI 和 EDI 分别传入偏移的低、高 32 位。读取位置超过文件末尾时返回 0，高位不会被截掉。负偏移返回 `EINVAL`。与 Linux 一样，在 RAMFS 上以 `O_APPEND` 打开文件时，`pwrite64` 会追加到末尾。两个调用都不会改变 `dup` 共享的位置。SD 挂载保持只读，控制台不支持定位读写。

每次启动 Linux 程序，文件创建掩码都从 `0022` 开始。[`umask`](https://github.com/torvalds/linux/blob/v6.12/kernel/sys.c#L1803-L1807) 返回旧掩码并保留新值的低 9 位。[i386 测试程序](tests/linux_umask.c)会检查默认掩码下请求 `0666` 得到 `0644` 文件，设置 `0027` 后请求 `0777` 得到 `0750` 目录。已存在的对象再次打开时权限不变。这些权限位用于单用户 VFS 的元数据和查询。

[修改权限](tests/linux_chmod.c)时只保留低 9 位，`umask` 不参与。`fchmod` 操作的是已打开的对象，删除后用同名路径创建的新文件不受影响。原始 `fchmodat` 接受三个参数。SD 卷保持只读，RAMFS 挂载根目录、设备、标准流及由 XPM 标记为已安装的文件拒绝修改。添加执行位不会把文件登记到 XPM。

[权限查询](https://github.com/torvalds/linux/blob/v6.12/fs/open.c#L439-L520)沿用 `stat` 的所有者权限位。原始 `faccessat` 只取三个参数。`faccessat2` 接受 `AT_EACCESS` 和 `AT_SYMLINK_NOFOLLOW`。在单用户、无符号链接的 VFS 中，这两个标志不改变结果。`AT_EMPTY_PATH` 配合空字符串还能[检查已删除但仍打开的文件](tests/linux_access.c)。在只读 SD 卷查询写权限返回 `EROFS`。这些调用只提供查询，不引入用户隔离。

[`fchdir`](https://github.com/torvalds/linux/blob/v6.12/fs/open.c#L547-L566) 可以通过已打开的目录或它的描述符副本切换程序的工作目录。随后关闭或复用该描述符，工作目录仍保持不变。已关闭的描述符和 `AT_FDCWD` 返回 `EBADF`，普通文件返回 `ENOTDIR`。[i386 测试程序](tests/linux_chdir.c)还会验证后续的相对路径访问是否落在新目录下。

[目录相对路径调用](https://github.com/torvalds/linux/blob/v6.12/arch/x86/entry/syscalls/syscall_32.tbl#L309-L316)使用绝对路径时忽略目录描述符。相对路径可使用 [AT_FDCWD](https://github.com/torvalds/linux/blob/v6.12/include/uapi/linux/fcntl.h#L84-L135) 指定程序当前目录，也可使用打开的目录及其描述符副本。[独立测试程序](tests/linux_at.c)检查跨目录替换、无效描述符和已移除文件的状态。下面的[模拟回放](tests/linux_at.py)连续执行两次同一份 ELF，并核对 shell 的工作目录和无关文件。

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_at.c -Output build/DIRFD.ELF
python -B tests/linux_at.py build/XilianOS.bin build/DIRFD.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_chdir.c -Output build/FCHDIR.ELF
python -B tests/linux_chdir.py build/XilianOS.bin build/FCHDIR.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_access.c -Output build/ACCESS.ELF
python -B tests/linux_access.py build/XilianOS.bin build/ACCESS.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_umask.c -Output build/UMASK.ELF
python -B tests/linux_umask.py build/XilianOS.bin build/UMASK.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_chmod.c -Output build/CHMOD.ELF
python -B tests/linux_chmod.py build/XilianOS.bin build/CHMOD.ELF
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_positioned.c -Output build/POSITION.ELF
python -B tests/linux_positioned.py build/XilianOS.bin build/POSITION.ELF
```

实板空闲且本机保留对应的内核和 `ABI.ELF` 时，可运行下面的对照测试。六份新编译的 ELF 会分别在 WSL Ubuntu 的临时目录和实板的独立 RAMFS 目录内执行。只有验证旧内核时才加相应的参数。`-LegacyDirFd` 要求五个目录相对路径调用都返回 `ENOSYS`，`-LegacyFchdir` 要求 `fchdir` 返回 `ENOSYS`，`-LegacyAccess` 要求三个权限查询都返回 `ENOSYS`，`-LegacyUmask` 要求 `umask` 返回 `ENOSYS`，`-LegacyChmod` 要求三个权限修改调用都返回 `ENOSYS`，`-LegacyPositioned` 要求 `pread64` 和 `pwrite64` 都返回 `ENOSYS`。这些选项只验证旧内核拒绝调用的行为。

```powershell
pwsh -NoProfile -File tests/linux_live.ps1 -Port COM4 -KernelPath build/XilianOS.bin -Uart -DirFd -Fchdir -Access -Umask -Chmod -Positioned
```

[改名测试](tests/linux_rename.c)直接调用 i386 系统调用，检查 inode、无效指针，以及目标文件被替换后旧描述符副本的读操作。构建当前内核后，用 Python Unicorn 运行[串口回放](tests/linux_rename.py)，同一个 ELF 会在模拟器内执行两次。在支持 i386 的 Linux 上，可以把新建的可写空目录作为唯一参数传给同一份 `RENAME.ELF`，对照运行结果。

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -LinuxAbi -Source tests/linux_rename.c -Output build/RENAME.ELF
python -B tests/linux_rename.py build/XilianOS.bin build/RENAME.ELF
```

[独立文件测试](tests/linux_files.c)在私有目录中以排他方式创建 stage2，测试成功后删除。常规内核可运行 `linux :files /ram`，成功时输出 `i386 files OK` 和 `Exit 0`。使用 `linux :files /sd/XOSTEST.TXT readonly` 仅检查已有文件的元数据、定位和读取。以下板级测试从 XL32 READY 开始，使用合成 FAT32 卷，不改写实卡。WSL Ubuntu 和开发板执行相同的 FILES.ELF。

```powershell
pwsh -NoProfile -File tests/linux_fs.ps1
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Idt -LinuxProbe
```

### 可编程 IDT

[内核中断表](kernel/idt.c)在端口 `0x99` 返回 `0x80` 且 `0x9A` 返回 `1` 时启用。每次启动 ELF 前，内核用 `LIDT` 装入一张 256 项的表，界限为 2047。应用返回或调用 `exit` 后，内核清除所有门的有效位并重新装载内核表。只有固定门的旧位流仍使用 `0x400`。

`run :idt` 为[测试 ELF](apps/idtcheck.c)临时安装额外的门。程序用 `SIDT` 核对表描述符，检查 `INT3` 嵌套 `INT 81h`、`INTO` 的两个分支和 `INT FFh`，通过 `INT 80h` 输出并退出。普通应用只安装系统调用门。未安装的向量触发板级故障，返回 ROM。

在 `XL32 READY` 下执行以下测试。第二条命令的 `-LinuxProbe` 可省略，启用时需要 WSL Ubuntu、GNU as 和 ld，以及能运行 i386 ELF 的 Linux 内核。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Test -CheckSD -Idt
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Idt -LinuxProbe
```

可选的 `-LinuxProbe` 分别在 Ubuntu 和板上运行同一份[入口测试](tests/linux_entry.s)，检查带空格的参数、环境、辅助向量、寄存器恢复、ENOSYS、EBADF 和 EFAULT。[测试专用观察代码](tests/trace_syscall.c)在内核分发入口核对全部六个实参，不进入常规内核。另将[独立的 write/exit 程序](tests/linux_i386.s)放入合成 FAT32 卷的 HELLO.ELF，检查原生和 Linux 两个入口。程序不依赖 libc，测试不修改实卡。

### INT 80h

配合 Xilian-32 [8310258](https://github.com/linbufan-create/xilian32/tree/8310258ef0ec74837566d41ba0f2ed94f919a123) 和本版内核，`run :int80` 会执行真实的 `CD 80` 指令。自检会输出 `INT 80h OK`，测试标准错误输出和堆管理，再主动以 42 退出。用 `run :int80 -` 测试串口输入，或用 `run :int80 /ram/note` 访问已有文件。内置示例通过端口 `0x99` 检查硬件能力，旧位流会提示不支持。使用 `-Int80` 编译的 ELF 文件需要配套的位流和内核。

使用 `-Int80` 可以让应用和配套 libc 都走中断入口。省略该参数时保留原有的间接调用。板级测试从 `XL32 READY` 开始，先临时上传内核，再用合成 FAT32 磁盘测试。两项测试均不改写 Flash 或 SD 卡内核。

```powershell
pwsh -NoProfile -File scripts/build_app.ps1 -Int80 -Libc -Source apps/libdemo.c -Output build/LIB80.ELF
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Test -CheckSD -Int80
pwsh -NoProfile -File tests/board.ps1 -Port COM4 -Int80
```

[应用加载器](kernel/app.c)在 ELF 运行期间启用 `0x80` 系统调用门。CPU 在应用栈上保存 EIP、CS 和算术标志。入口代码保存 ECX、EDX，复用已有的内核栈切换和系统调用分发逻辑，通常通过 `IRETD` 返回。调用 `exit` 时直接回到 Shell。两种入口共用 12 个系统调用。当前为同级执行，没有硬件特权隔离。

### 旧调用门和共享 ABI

包含 [apps/syscall.h](apps/syscall.h) 并从 xos_main 传递 API 指针。原始 v1 字段保留在相同的偏移处。使用附加门的应用程序需要构建此扩展的内核。早期的仅 ELF 构建无法提供它。门是此 CPU 上的普通间接调用。它在没有硬件特权转换的情况下切换回内核堆栈。只运行受信任的程序。

系统调用子集参考了 [Linux i386 编号](https://github.com/torvalds/linux/blob/master/arch/x86/entry/syscalls/syscall_32.tbl)和[寄存器约定](https://man7.org/linux/man-pages/man2/syscall.2.html)。EAX 传入调用号并接收返回值。原生封装使用 EBX、ECX 和 EDX。内核还接收 ESI、EDI 和 EBP 中的第 4 至第 6 个参数。错误是负 errno 值，具有原始 brk 语义。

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

[断点](https://man7.org/linux/man-pages/man2/brk.2.html)从最高加载段的 16 字节对齐结束处开始，包括 BSS。最大值是 0x780000。增长堆会将新字节清零。原生程序的指针必须在应用程序映像/堆或应用程序堆栈和参数区域内。系统调用缓冲区上的检查无法保护内存免受直接机器指令的影响。正常返回和显式退出都关闭描述符。RAM 文件仍然可用。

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

使用 PowerShell 7、NASM、Clang、GNU ar、objcopy、objdump 和 LLD（或 Windows rust-lld）。使用 [Xilian-32 at 8310258](https://github.com/linbufan-create/xilian32/tree/8310258ef0ec74837566d41ba0f2ed94f919a123)。脚本默认为 C:\Tools\x86_cpu_from_scratch。如果需要，使用 -Hardware 传递不同的检出。首次构建将 [FatFs R0.16 by ChaN](https://elm-chan.org/fsw/ff/) 下载到 build/ff16.zip。[准备脚本](scripts/fatfs.ps1)在提取前检查 SHA-256，保留上游通知，启用 CP437 的长文件名支持，并防止一个簇计数除法成为紧凑 CPU 上不支持的 BSF 指令。保留归档以进行离线重建。参见 [LICENSE](LICENSE) 和依赖通知。

```powershell
pwsh -NoProfile -File scripts/build.ps1
```

输出是 build/XilianOS.bin。在 XL32 READY 时使用以下命令构建、上传临时内核，然后打开控制台。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4
```

## SPI Flash 独立内核区

[独立内核启动方案](docs/spi_boot.md)把引导程序和串口 ROM 放在 FPGA 配置里，内核从外部 Flash 读入 SDRAM。单镜像方案从 `0x400000` 读取 XOS1，内核上限为 192 KiB。

[双镜像方案](docs/spi_boot.md#pair-layout-for-the-cyrene-desktop)优先启动 `0x420000` 的桌面内核 B，保留 `0x400000` 的恢复内核 A。每个区域为 128 KiB，包含 16 字节头。引导程序会检查地址、长度和 CRC32，两份内核均无效时尝试 SD 卡，再回到 USB 串口。启动时可通过[选择脚本](scripts/select_boot.ps1)发送 A、S、U，分别进入恢复内核、SD 卡或串口加载器。进入系统后可以用 `sdboot` 或 `halt`。临时安装器会先核对 A 的完整内容，只允许向全空的 B 写入一次，不支持原地更新。

开发板已经运行桌面内核时，用 `pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Desktop Menu` 接入电脑键盘，按 1 进入 TUI、2 进入 GUI、3 回到命令行。请按实际情况替换 COM4。

## 内置内核的 Flash 启动

此构建自动使用 `-ShellOnly -FitProm`，把 C2 显示控制器、启动程序和压缩内核一起放入 FPGA 配置。链接时移除未引用的内核段，并去掉内嵌程序的符号表，保留用于逐字节比对的 ABI.ELF。保留控制台和帧缓冲功能，使用昔涟桌面请选独立 SPI 内核或串口加载版。上电直接启动内置系统，无需从串口上传，也不依赖 SD 上的启动文件。以下命令只构建文件。写外部 Flash 会替换启动配置，应先保留已核验的旧配置，再用 SRAM 测试同一份新位流。

```powershell
pwsh -NoProfile -File scripts/build_flash.ps1
pwsh -NoProfile -File tests/embedded.ps1
pwsh -NoProfile -File C:/Tools/x86_cpu_from_scratch/scripts/build_tn20.ps1 -Video -SdWrite -BootImage ./build/embedded.bin
```

需要支持 `-SplitSections` 和扩展 pROM 计数器的[硬件分支](https://github.com/linbufan-create/xilian32/tree/feat/hd-scanout)。构建后可运行 `python -B tests/compact_uart.py --embedded`，在紧凑核 RTL 中验证解压、CRC、内核交接和 Linux ABI，无需写入 Flash。[构建脚本](scripts/build_flash.ps1)使用 WSL Ubuntu 中的 Python 3 和 liblz4 将 XOS1 压成单个 [LZ4 块](https://github.com/lz4/lz4/blob/dev/doc/lz4_Block_format.md)。ROM 校验 XL33 后，[引导程序](boot/embedded.c)将内核解压到 SDRAM 的 0x40000，验证长度、地址及 CRC32，再由 0x80000 的交接代码复制到 0x2000 执行。校验失败则返回串口加载器。C2 配置下压缩内核与引导程序合计最多 50 KiB，每次构建均应核查资源和时序。

- `halt` 返回 XL32 READY。重新加载 FPGA 配置或断电重启即可再次启动 Flash 内的系统。
- `sdboot` 从卡上读取受信任的 /XOSBOOT.BIN。加载成功会替换当前会话和 RAMFS，文件无效则留在原 Shell。此命令不改写 SD 文件或 Flash。
- 省略 `-SdWrite` 可构建只读 SD 硬件。启用它可保留原有的 `save` 新建文件功能，启动时不会执行保存。

## SD 内核启动

单独构建的 SD 优先配置在 0x2000 启动一个小的[只读第一级](boot/stage1.c)。该级从 FAT32 根目录读取 XOSBOOT.BIN 到 0x40000，验证它并将一个短的[交接例程](boot/handoff.asm)复制到 0x80000。该例程将有效负载复制到第一级之上，将 ESP 重置为 0x800000 并跳转到 0x2000。SDK 启动清除新的 BSS。文件缺失、读取错误、无效头或 CRC 失败返回 XL32 READY。只使用受信任的卡。CRC 检测损坏，不认证可执行代码。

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

- 使用大写的 8.3 名称，包含字母、数字或下划线。普通 `save` 命令最多写入 192 KiB 加 16 字节。使用已备份、干净、健康的 SDHC/SDXC 卡，具有 MBR FAT32 分区、两个镜像 FAT，根簇 2 包含在一个具有空闲条目的簇中。卷和分区长度必须匹配。只读访问也适用于支持的超软盘。写入不适用。
- [发布](kernel/sd_publish.h)在[内存扇区覆盖](kernel/sd_overlay.h)上使用 FatFs 创建新和同步，完整 Tang 内核借用空闲应用内存暂存最多 4096 个扇区，精简 Shell 版保留 512 个槽。它在物理写入之前检查文件内容、现有目录字节、分配更改和受影响的 FAT 副本。碎片分配可能超出覆盖或扫描预算，并在提交前失败。
- 提交写入数据、辅助 FAT、主 FAT、如果存在的咨询 FSInfo 提示，然后是目录条目。它通过回读检查每个扇区，重新挂载并比较整个文件。提交错误会禁用会话的进一步发布。重试前离线检查卡。FAT32 不会记录这些更改的日志。移除或电源丢失可能会泄漏簇、拆分 FAT 副本或损坏目录。永远不要中断活动写入。受信任的本机程序在此 CPU 上保留直接端口访问。

## 板检查

参见 [SD 启动检查](tests/sd_boot.md)了解测试的工件和限制。

在运行内核且插入卡的情况下，运行第一个测试。在 XL32 READY 时省略 -Attach 以先上传。省略 -CheckSD 以跳过物理介质。测试覆盖 RAM 备注，检查 shell 行为并返回 XL32 READY。第二个测试使用合成磁盘代替 SPI 上传单独的内核。

```powershell
pwsh -NoProfile -File scripts/boot.ps1 -Port COM4 -Attach -Test -CheckSD
pwsh -NoProfile -File tests/board.ps1 -Port COM4
```

[测试夹具](tests/fixture.c)练习第二个主分区、跨簇的 CRLF 碎片文件、类似提示的文本、控制字节、空文件、缺失路径和注入的扇区失败。两个测试都在加载器中完成。重新加载 SRAM 位流以重复 SD 启动测试。板夹具还加载四个单独链接的 ELF 文件，检查负退出状态和重复启动，并拒绝无效和不可读的文件。它运行夹具中的 SYSCHECK.ELF 以跨簇边界读取另一个文件。它检查描述符耗尽、退出清理、stdin 回显、缺失文件和注入的 I/O 错误。[LIBTEST.ELF](tests/libc_check.c)检查格式化 I/O、堆重用、元数据、目录迭代、同时句柄、跨碎片数据的 seek、EOF、错误和只读强制执行。失败时其退出代码是源行。这些是实际 CPU 上的合成 FAT32 扇区。使用主机 GCC 运行 `pwsh -NoProfile -File tests/elf32.ps1` 进行独立的头变异和段复制检查。板夹具还练习混合挂载、追加和跨块写入、描述符清理、失败复制清理和从 RAMFS 执行 ELF。使用 GCC 运行 `pwsh -NoProfile -File tests/ramfs.ps1` 进行全池和节点耗尽、回滚、零填充和主机内存数组中的重用。在 `scripts/build.ps1 -Pack` 之后，使用 GCC 运行 `pwsh -NoProfile -File tests/publish.ps1`。合成 MBR 磁盘测试实际的 FatFs 后端、头和 CRC 拒绝、重复名称、不匹配的 FAT，以及每个提交位置的失败写入。这些检查模拟返回的 I/O 失败，而不是扇区撕裂或物理电源丢失。