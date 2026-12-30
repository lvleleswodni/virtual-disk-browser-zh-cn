# 虚拟磁盘浏览器

无需启动虚拟机即可在 Windows 和 Linux 下浏览并复制虚拟机磁盘中的文件。支持 VMware VMDK、VirtualBox VDI、Hyper-V VHD/VHDX 和 QEMU QCOW2 磁盘，同样支持损坏或不完整的磁盘。

![图标](assets/icon.png)

## 支持的映像格式

### VMware：VMDK

| 变体 | 常见来源 |
|---|---|
| monolithicSparse（单个可增长文件） | VMware Workstation/Player、VirtualBox、QEMU |
| twoGbMaxExtentSparse（`disk-s001.vmdk` ...） | VMware Workstation 拆分磁盘 |
| monolithicFlat / twoGbMaxExtentFlat（`-flat.vmdk`、`-f001.vmdk`） | 预分配磁盘、VirtualBox 固定磁盘 |
| vmfs / ESXi（`disk.vmdk` + `disk-flat.vmdk`） | ESXi 数据存储 |
| streamOptimized（压缩） | OVA / OVF 导出、云映像 |
| vmfsSparse / COWD | ESX 快照 |
| 快照链（`disk-000001.vmdk`） | VMware 快照 |

### VirtualBox：VDI

| 变体 | 常见来源 |
|---|---|
| 动态和固定 `.vdi` | VirtualBox 默认磁盘格式 |
| 差异磁盘（`Snapshots/{uuid}.vdi`） | VirtualBox 快照 |

VDI 快照不记录父磁盘的位置，只记录父磁盘的 UUID。程序会在快照所在文件夹及其上一级文件夹中查找匹配的 `.vdi` 文件，这正是 VirtualBox 虚拟机的常规目录结构。

### Microsoft：VHD 和 VHDX

| 变体 | 常见来源 |
|---|---|
| VHD 固定、动态、差异 | Virtual PC、Hyper-V（旧版）、Azure、Disk2vhd、VirtualBox |
| VHDX 固定、动态、差异（512 或 4096 字节扇区） | Hyper-V、Windows 备份、Windows“创建 VHD” |

### QEMU / KVM：QCOW2

| 变体 | 常见来源 |
|---|---|
| QCOW2 v2/v3（`.qcow2`）：zlib 或 zstd 压缩、零簇、扩展 L2、外部数据文件 | QEMU/KVM、Proxmox、libvirt/virt-manager、GNS3、OpenStack |
| QCOW2 后备链（覆盖层 → 基础层，基础层可为 QCOW2、VMDK 或原始映像） | `qemu-img create -b`、libvirt 外部快照 |
| QCOW2 内部快照（在 **信息** 中列出） | `qemu-img snapshot`、`virsh snapshot-create` |
| 旧版 QCOW v1（`.qcow`） | 旧版 QEMU |

### 其他

原始映像（`.img`、`.raw`、`.dd`），来自 dd 或 qemu。

加密的 QCOW 映像（AES 或 LUKS）可以识别，但无法读取。

分区表：MBR（含扩展/逻辑分区）、GPT，以及 Linux LVM2（线性与条带逻辑卷）。

文件系统：

* Windows：NTFS、FAT12/16/32、exFAT
* Linux：ext2/3/4、XFS（内置读取器），以及 LVM
* 其他：HFS+、APFS、UFS/FFS、ISO9660

Btrfs、ReFS、ZFS 以及加密卷（BitLocker、LUKS）可以识别并标注，但无法浏览，仍可将其导出为原始映像供其他工具处理。

## 损坏的磁盘

浏览器遇到首个错误时不会放弃。无法读取的数据会用零替换，并记录在 **工具 > 问题日志** 中，因此仍然完好的内容都可以复制出来。磁盘映像文件始终只以只读方式打开。

**VMDK**

* **grain 目录或表损坏：** 回退到 VMware 保留的冗余副本。
* **streamOptimized/OVA 磁盘被截断**（下载或复制中断）：通过扫描压缩 grain 标记重建 grain 索引。
* **压缩 grain 损坏：** 保留能解压出的数据，其余部分用零填充。
* **描述符 `.vmdk` 丢失：** 打开 `disk-s001.vmdk`，程序会自动重新组合拆分的扩展区。
* **描述符中的路径指向其他机器**（`/vmfs/volumes/...`、`C:\VMs\...`）：改为在描述符所在文件夹中查找文件。

**VDI、VHD 和 VHDX**

* **VHD 页脚缺失或损坏**（例如复制时被截断）：使用动态磁盘开头保存的页脚副本。
* **VHDX 头部或区域表损坏：** 使用第二份副本。
* **VHDX 未正常关闭**（主机崩溃或断电）：在其日志中尚未完成的元数据更新会在内存中重放，文件本身不会被修改。
* **固定 VDI 的块映射损坏：** 按固定磁盘始终采用的线性布局读取。

**QCOW2**

* **L2 表指针损坏：** 在映像的内部快照中查找同一张表，从而返回较早的数据而非零。
* **被截断、被标记为脏或被 QEMU 标记为损坏：** 仍继续读取。超出文件末尾的簇和损坏的压缩簇用零填充。

**所有格式**

* **缺少扩展区、父磁盘或后备文件：** 仅快照未更改的区域按零读取，快照自身存储的数据仍可读取。
* **GPT 损坏：** 使用磁盘末尾的备份 GPT。
* **分区表被清除或破坏：** 使用 **深度扫描** 按签名查找 NTFS、FAT、exFAT、ext 和 XFS 文件系统。
* **NTFS / FAT32 / exFAT 引导扇区损坏：** 使用备份引导扇区。
* **ext 超级块损坏：** 使用备份超级块。
* **LVM 元数据损坏：** 尝试元数据环形缓冲区中的较早副本。
* **目录或文件损坏：** 显示部分列表，无法读取的块用零填充。
* **磁盘仍无法读取：** 使用 **工具 > 将卷/磁盘导出为原始映像**，写出普通 `.img` 供取证工具处理。

NTFS、FAT 和 ext 上已删除的文件可通过 **已删除** 复选框显示并复制出来（尽力而为）。

## 使用方法

### 图形界面

运行 `VirtualDiskBrowser.exe`（Windows）或 `./virtualdiskbrowser`（Linux），然后选择 **打开映像** 并选取磁盘文件，也可以将磁盘文件拖到程序图标上。

对于快照，请打开链中最新的文件，其父磁盘或基础磁盘会自动查找。

* **拆分或快照 VMDK：** 选择较小的描述符 `.vmdk`。
* **VirtualBox 快照：** 选择 `Snapshots/` 中的 `.vdi`。
* **差异 VHD/VHDX 或 QCOW2 覆盖层：** 选择子文件。

主窗口说明：

* 左侧窗格显示磁盘、分区、LVM 卷和文件夹。
* 双击文件夹将其打开，双击文件进行预览（文本、十六进制、PNG/GIF）。
* 选择文件或文件夹，然后选择 **复制到...**（或右键菜单），也可使用 Ctrl+E。
* **操作 > 复制整个卷到...** 可提取全部内容。
* **用默认应用程序打开** 会将文件提取到临时文件夹并打开。
* **信息** 显示格式、块或 grain 大小、父链，以及分区和文件系统详情。

### 命令行

Linux 二进制文件已包含命令行功能。Windows 下请使用 `vdbrowser-cli.exe`。

```bash
vdbrowser-cli info disk.vhdx
```

```bash
vdbrowser-cli ls disk.vdi -p 1 /Users -r
```

```bash
vdbrowser-cli extract disk.vmdk -p 1 /Users/me/Documents -o ./recovered
```

```bash
vdbrowser-cli cat disk.qcow2 -p 2 /etc/fstab
```

```bash
vdbrowser-cli export disk.vhd -p 3 -o partition3.img
```

选项：

* `-p N`：卷编号，与 `info` 中列出的一致。
* `--deep`：深度扫描丢失的分区。
* `--rebuild-index`：重新扫描 streamOptimized VMDK，而不信任其索引。
* `-d`：包含已删除的条目。
* `-s`：提取时包含文件系统元数据文件（如 NTFS 的 `$MFT`）。
* `-v`：显示问题日志。

## 从源码运行

```bash
pip install -r requirements.txt
```

```bash
python main.py
```

Linux 下需要安装 tkinter（`sudo apt install python3-tk` 或 `sudo dnf install python3-tkinter`）。

## 构建可执行文件

产物为单个自包含文件，目标计算机无需安装 Python。

**Windows：** 运行 `build_windows.bat`，生成 `dist\VirtualDiskBrowser.exe`（图形界面）和 `dist\vdbrowser-cli.exe`（命令行）。

**Linux 原生构建：** 运行 `./build_linux.sh`，生成 `dist/virtualdiskbrowser`。请在需要支持的最旧发行版上构建，因为二进制文件要求不低于该版本的 glibc。

**Linux 使用 Docker 构建**（可在任意系统上执行）：运行 `./build_linux_docker.sh`。它在 Debian 11（glibc 2.31）上构建，生成 `dist-linux/virtualdiskbrowser`，可运行于 Ubuntu 20.04+、Debian 11+、RHEL/Rocky/Alma 9+、Fedora 等系统。

PyInstaller 不支持交叉编译：Windows exe 需在 Windows 上构建，Linux 二进制文件需在 Linux 或 Docker 中构建。

## 测试

测试映像由真实工具创建的真实磁盘生成：

* **`tests/make_test_images.sh`**（Docker）：使用 mkfs.ntfs、mkfs.vfat、mkfs.ext4、mkfs.xfs、LVM 和 qemu-img 构建 NTFS/FAT/ext4/XFS/LVM 磁盘，将其转换为各种 VMDK 子格式，然后运行：
  * `make_qcow_images.sh`，生成 QCOW2 和 QCOW 变体；
  * `make_qemu_formats.sh`，生成 qemu 制作的 VHD、VHDX 和 VDI 变体。
* **`tests/make_vbox_images.sh`**（需已安装 VirtualBox）：使用 `VBoxManage` 构建 VDI 和 VHD 磁盘，包括写入过数据的差异磁盘。参考输出由 VirtualBox 自身生成。脚本使用一次性的 `VBOX_USER_HOME`，不会改动你的 VirtualBox 注册表。

```bash
docker run --rm --privileged -v "$PWD/tests:/tests" debian:bookworm bash /tests/make_test_images.sh
```

```bash
bash tests/make_vbox_images.sh
```

```bash
python tests/test_images.py
```

测试检查内容：

* 对每种格式变体和快照链，将整盘 SHA-256 与创建工具自身的原始输出（qemu-img 或 VirtualBox）比对
* 对每个文件系统，按清单逐文件比对 SHA-256
* 截断、损坏和文件缺失场景下的恢复能力，包括 VHDX 日志重放

差异 VHDX 磁盘按公开规范实现，但未纳入测试。此处没有工具能够创建它们（需要 Hyper-V）。

## 目录结构

```
main.py                入口点（图形界面；指定子命令时为命令行）
vdbrowser/disk.py      块设备基础操作、出错填零读取、问题日志
vdbrowser/vmdk.py      VMDK 描述符/稀疏/流/COWD/平面读取器与格式检测
vdbrowser/vdi.py       VirtualBox VDI 读取器、按 UUID 查找快照父盘
vdbrowser/vhd.py       VHD 与 VHDX 读取器、VHDX 日志重放
vdbrowser/qcow.py      QCOW2 (v2/v3) 与 QCOW v1 读取器、后备链、快照回退
vdbrowser/volumes.py   MBR/GPT/LVM2 解析、文件系统签名、深度扫描
vdbrowser/fs.py        Sleuth Kit (pytsk3) 后端、引导扇区/超级块回退
vdbrowser/xfs.py       只读 XFS 驱动
vdbrowser/core.py      会话对象、递归提取、原始映像导出
vdbrowser/gui.py       tkinter 界面
vdbrowser/cli.py       命令行界面
```

## 许可说明

NTFS/FAT/ext/HFS 的文件系统解析通过 `pytsk3` 使用 The Sleuth Kit（Apache 2.0 / IBM Public License / CPL）。再分发可执行文件时请保留这些声明。
