"""Command line interface (useful on headless Linux servers and for scripting)."""

import argparse
import os
import sys

from . import APP_NAME, __version__
from .core import Session, extract, export_raw, resolve, entry_path, fmt_time
from .disk import fmt_size

COMMANDS = ("info", "ls", "extract", "cat", "export")

_ARGPARSE_ZH = {
    "usage: ": "用法：",
    "positional arguments": "参数",
    "optional arguments": "选项",
    "options": "选项",
    "show this help message and exit": "显示此帮助信息并退出",
    "show program's version number and exit": "显示程序版本号并退出",
    "%(prog)s: error: %(message)s\n": "%(prog)s：错误：%(message)s\n",
    "the following arguments are required: %s": "缺少必需的参数：%s",
    "unrecognized arguments: %s": "无法识别的参数：%s",
    "argument %(argument_name)s: %(message)s": "参数 %(argument_name)s：%(message)s",
    "expected one argument": "应提供一个参数",
}
argparse._ = lambda s: _ARGPARSE_ZH.get(s, s)


def _volume(sess, number):
    vols = sess.all_volumes()
    if not vols:
        sys.exit("未找到卷（请尝试 --deep）")
    if number is None:
        browsable = [v for v in vols if v.fs_hint and v.fs_hint not in ("LVM2 物理卷", "Linux 交换分区")]
        if len(browsable) == 1:
            return browsable[0]
        sys.exit("找到多个卷 - 请使用 -p N 指定（参见“info”）")
    if not 1 <= number <= len(vols):
        sys.exit(f"卷编号必须为 1..{len(vols)}")
    return vols[number - 1]


def cmd_info(sess, args):
    for k, v in sess.disk.info():
        print(f"{k:<20} {v}")
    print(f"{'分区方案':<20} {sess.scheme}")
    print()
    for i, v in enumerate(sess.all_volumes(), 1):
        print(f"[{i}] {v.label:<34} {v.fs_hint or '?':<12} {fmt_size(v.size):>10}   {v.kind}"
              + (f"  ({v.note})" if v.note else ""))


def _print_listing(fs, entry, recursive, deleted, prefix=""):
    for c in sorted(fs.list_dir(entry), key=lambda x: (not x.is_dir, x.name.lower())):
        if c.deleted and not deleted:
            continue
        c.parent = entry
        flag = "D" if c.deleted else " "
        kind = {"dir": "<DIR>", "link": "<LNK>"}.get(c.kind, fmt_size(c.size))
        print(f"{flag} {fmt_time(c.mtime):19} {kind:>10}  {prefix}{c.name}{'/' if c.is_dir else ''}")
        if recursive and c.is_dir and not c.deleted:
            _print_listing(fs, c, recursive, deleted, prefix + c.name + "/")


def cmd_ls(sess, args):
    fs = sess.filesystem(_volume(sess, args.partition))
    entry = resolve(fs, args.path or "/")
    if not entry.is_dir:
        print(f"{fmt_size(entry.size):>10}  {entry_path(entry)}")
        return
    _print_listing(fs, entry, args.recursive, args.deleted)


def cmd_extract(sess, args):
    fs = sess.filesystem(_volume(sess, args.partition))
    entries = [resolve(fs, p) for p in (args.paths or ["/"])]
    if len(entries) == 1 and entries[0].name == "":
        entries = [e for e in fs.list_dir(entries[0])
                   if (args.system or not e.system) and (args.deleted or not e.deleted)]
    last = [0]

    def progress(st):
        if args.quiet:
            return
        if st.files != last[0]:
            last[0] = st.files
            sys.stderr.write(f"\r{st.summary()[:100]:<100}")
            sys.stderr.flush()

    before = sess.errors.count
    st = extract(fs, entries, args.output, sess.errors, progress=progress,
                 include_deleted=args.deleted, include_system=args.system)
    if not args.quiet:
        sys.stderr.write("\n")
    print(f"已提取 {st.summary()} 至 {args.output}")
    if sess.errors.count > before:
        print(f"遇到 {sess.errors.count - before} 个问题 - 使用 -v 可列出", file=sys.stderr)


def cmd_cat(sess, args):
    fs = sess.filesystem(_volume(sess, args.partition))
    e = resolve(fs, args.path)
    out = sys.stdout.buffer
    for chunk in fs.iter_content(e):
        out.write(chunk)
    out.flush()


def cmd_export(sess, args):
    img = sess.disk if args.partition is None else _volume(sess, args.partition).image

    def progress(d, t):
        if not args.quiet:
            sys.stderr.write(f"\r{fmt_size(d)} / {fmt_size(t)}   ")
    n = export_raw(img, args.output, progress=progress)
    if not args.quiet:
        sys.stderr.write("\n")
    print(f"已写入 {fmt_size(n)} 至 {args.output}")


def build_parser():
    p = argparse.ArgumentParser(prog="vdbrowser", description=f"{APP_NAME} {__version__} - 命令行模式。"
                                "不带参数运行可启动图形界面。")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("image", help="VMDK、VDI、VHD/VHDX、QCOW2/QCOW 或原始磁盘映像")
        sp.add_argument("--deep", action="store_true", help="深度扫描丢失的分区")
        sp.add_argument("--rebuild-index", action="store_true",
                        help="通过扫描重建 streamOptimized 的 grain 索引")
        sp.add_argument("-v", "--verbose", action="store_true", help="显示问题日志")

    sp = sub.add_parser("info", help="显示映像、分区和卷信息")
    common(sp)
    sp = sub.add_parser("ls", help="列出目录内容")
    common(sp)
    sp.add_argument("path", nargs="?", default="/")
    sp.add_argument("-p", "--partition", type=int, help="“info” 中列出的卷编号")
    sp.add_argument("-r", "--recursive", action="store_true")
    sp.add_argument("-d", "--deleted", action="store_true", help="包含已删除的条目")
    sp = sub.add_parser("extract", help="从映像中复制文件/文件夹")
    common(sp)
    sp.add_argument("paths", nargs="*", help="卷内的路径（默认为全部）")
    sp.add_argument("-p", "--partition", type=int)
    sp.add_argument("-o", "--output", required=True, help="目标文件夹")
    sp.add_argument("-d", "--deleted", action="store_true", help="同时尝试恢复已删除的条目")
    sp.add_argument("-s", "--system", action="store_true",
                    help="包含文件系统元数据文件（如 NTFS 的 $MFT）")
    sp.add_argument("-q", "--quiet", action="store_true")
    sp = sub.add_parser("cat", help="将文件内容输出到标准输出")
    common(sp)
    sp.add_argument("path")
    sp.add_argument("-p", "--partition", type=int)
    sp = sub.add_parser("export", help="将磁盘或某个卷保存为原始 .img 映像")
    common(sp)
    sp.add_argument("-p", "--partition", type=int, help="卷编号（默认为整个磁盘）")
    sp.add_argument("-o", "--output", required=True)
    sp.add_argument("-q", "--quiet", action="store_true")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not os.path.isfile(args.image):
        sys.exit(f"未找到文件：{args.image}")
    sess = Session(args.image, deep=args.deep, rebuild_stream_index=args.rebuild_index)
    try:
        {"info": cmd_info, "ls": cmd_ls, "extract": cmd_extract, "cat": cmd_cat,
         "export": cmd_export}[args.cmd](sess, args)
    except FileNotFoundError as e:
        sys.exit(f"未找到：{e}")
    except RuntimeError as e:
        sys.exit(str(e))
    finally:
        if args.verbose and sess.errors.count:
            print(f"\n共 {sess.errors.count} 个问题：", file=sys.stderr)
            for m in sess.errors.items:
                print("  " + m, file=sys.stderr)
        sess.close()
