#!/usr/bin/env python3
"""Port ZeroMount VFS hooks from the Linux 5.10 integration patch to OPPO's 4.14 tree.

The upstream driver/header are extracted from the pinned patch. Existing VFS
hook points are inserted against the 4.14 source layout, with fail-closed
uniqueness checks so an unexpected source revision stops the build.
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def read(root: Path, rel: str) -> str:
    p = root / rel
    if not p.is_file():
        raise SystemExit(f"missing required source file: {rel}")
    return p.read_text()


def write(root: Path, rel: str, value: str) -> None:
    (root / rel).write_text(value)


def replace_once(s: str, old: str, new: str, label: str) -> str:
    n = s.count(old)
    if n != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {n}: {old[:100]!r}")
    return s.replace(old, new, 1)


def add_include(root: Path, rel: str, anchor: str, include: str) -> None:
    s = read(root, rel)
    if include in s:
        return
    s = replace_once(s, anchor, anchor + include, f"{rel} include")
    write(root, rel, s)


def function_span(s: str, signature: str) -> tuple[int, int]:
    start = s.find(signature)
    if start < 0:
        raise SystemExit(f"function not found: {signature}")
    brace = s.find("{", start)
    if brace < 0:
        raise SystemExit(f"function opening brace not found: {signature}")
    depth = 0
    state = "code"
    i = brace
    while i < len(s):
        ch = s[i]
        nxt = s[i + 1] if i + 1 < len(s) else ""
        if state == "code":
            if ch == "/" and nxt == "*":
                state = "block"; i += 2; continue
            if ch == "/" and nxt == "/":
                state = "line"; i += 2; continue
            if ch == '"':
                state = "string"; i += 1; continue
            if ch == "'":
                state = "char"; i += 1; continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return start, i + 1
        elif state == "block":
            if ch == "*" and nxt == "/":
                state = "code"; i += 2; continue
        elif state == "line":
            if ch == "\n":
                state = "code"
        elif state == "string":
            if ch == "\\":
                i += 2; continue
            if ch == '"':
                state = "code"
        elif state == "char":
            if ch == "\\":
                i += 2; continue
            if ch == "'":
                state = "code"
        i += 1
    raise SystemExit(f"function closing brace not found: {signature}")


def mutate_function(root: Path, rel: str, signature: str, mutator) -> None:
    s = read(root, rel)
    start, end = function_span(s, signature)
    part = s[start:end]
    new_part = mutator(part)
    if new_part != part:
        write(root, rel, s[:start] + new_part + s[end:])


def port_config_and_build_files(root: Path) -> None:
    p = read(root, "fs/Kconfig")
    if "config ZEROMOUNT" not in p:
        anchor = 'menu "Pseudo filesystems"\n'
        block = (
            'config ZEROMOUNT\n'
            '\tbool "ZeroMount Path Redirection Subsystem"\n'
            '\tdefault y\n'
            '\thelp\n'
            '\t  Virtual path redirection and file injection without mounts.\n\n'
        )
        p = replace_once(p, anchor, block + anchor, "fs/Kconfig insertion")
        write(root, "fs/Kconfig", p)

    p = read(root, "fs/Makefile")
    line = "obj-$(CONFIG_ZEROMOUNT)\t\t+= zeromount.o\n"
    if "zeromount.o" not in p:
        p = p.rstrip() + "\n" + line
        write(root, "fs/Makefile", p)


def port_dcache(root: Path) -> None:
    rel = "fs/dcache.c"
    add_include(root, rel, "#include <linux/prefetch.h>\n",
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    snippet = r'''
#ifdef CONFIG_ZEROMOUNT
	if (path->dentry && d_backing_inode(path->dentry)) {
		char *v_path = zeromount_get_static_vpath(d_backing_inode(path->dentry));

		if (v_path) {
			int len = strlen(v_path);
			if (buflen < len + 1) {
				kfree(v_path);
				return ERR_PTR(-ENAMETOOLONG);
			}
			*--res = '\0';
			res -= len;
			memcpy(res, v_path, len);
			kfree(v_path);
			return res;
		}
	}
#endif

'''
    def m(part: str) -> str:
        if "zeromount_get_static_vpath" in part:
            return part
        anchor = "\tint error;\n"
        return replace_once(part, anchor, anchor + snippet, "dcache d_path hook")
    mutate_function(root, rel, "char *d_path(const struct path *path, char *buf, int buflen)", m)


def port_namei(root: Path) -> None:
    rel = "fs/namei.c"
    add_include(root, rel, '#include "mount.h"\n',
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")

    def getname(part: str) -> str:
        if "zeromount_getname_hook" in part:
            return part
        return replace_once(part, "\taudit_getname(result);\n\treturn result;",
            "\taudit_getname(result);\n#ifdef CONFIG_ZEROMOUNT\n"
            "\tif (!IS_ERR(result))\n\t\tresult = zeromount_getname_hook(result);\n"
            "#endif\n\treturn result;", "namei getname hook")
    mutate_function(root, rel, "getname_flags(const char __user *filename, int flags, int *empty)", getname)

    perm_snippet = (
        "#ifdef CONFIG_ZEROMOUNT\n"
        "\tif (zeromount_is_injected_file(inode)) {\n"
        "\t\tif (mask & MAY_WRITE)\n"
        "\t\t\treturn -EACCES;\n"
        "\t\treturn 0;\n"
        "\t}\n"
        "\tif (S_ISDIR(inode->i_mode) && zeromount_is_traversal_allowed(inode, mask))\n"
        "\t\treturn 0;\n"
        "#endif\n\n"
    )
    def generic(part: str) -> str:
        if "zeromount_is_injected_file" in part:
            return part
        return replace_once(part, "\tint ret;\n", "\tint ret;\n\n" + perm_snippet,
                            "generic_permission hook")
    mutate_function(root, rel, "int generic_permission(struct inode *inode, int mask)", generic)

    # This vendor tree exposes inode_permission2(mnt, ...) rather than the
    # older single-argument inode_permission hook in the upstream 5.10 patch.
    def inode_perm(part: str) -> str:
        if "zeromount_is_injected_file" in part:
            return part
        anchor = "\tif (retval)\n\t\treturn retval;\n\treturn __inode_permission2(mnt, inode, mask);"
        return replace_once(part, anchor,
            "\tif (retval)\n\t\treturn retval;\n" + perm_snippet +
            "\treturn __inode_permission2(mnt, inode, mask);",
            "inode_permission2 hook")
    mutate_function(root, rel,
                    "int inode_permission2(struct vfsmount *mnt, struct inode *inode, int mask)",
                    inode_perm)


def port_proc_base(root: Path) -> None:
    rel = "fs/proc/base.c"
    add_include(root, rel, '#include "internal.h"\n',
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    snippet = r'''
#ifdef CONFIG_ZEROMOUNT
	if (!zeromount_should_skip() && path->dentry) {
		struct inode *inode = d_backing_inode(path->dentry);
		if (inode) {
			char *vpath = zeromount_get_static_vpath(inode);
			if (vpath) {
				int vlen = strlen(vpath);
				if (vlen > buflen)
					vlen = buflen;
				if (copy_to_user(buffer, vpath, vlen) == 0) {
					kfree(vpath);
					free_page((unsigned long)tmp);
					return vlen;
				}
				kfree(vpath);
			}
		}
	}
#endif

'''
    def m(part: str) -> str:
        if "zeromount_get_static_vpath" in part:
            return part
        return replace_once(part, "\tif (!tmp)\n\t\treturn -ENOMEM;\n",
                            "\tif (!tmp)\n\t\treturn -ENOMEM;\n\n" + snippet,
                            "proc readlink hook")
    mutate_function(root, rel,
                    "static int do_proc_readlink(struct path *path, char __user *buffer, int buflen)",
                    m)


def port_task_mmu(root: Path) -> None:
    rel = "fs/proc/task_mmu.c"
    add_include(root, rel, "#include <linux/uaccess.h>\n",
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    def m(part: str) -> str:
        if "zeromount_spoof_mmap_metadata" in part:
            return part
        anchor = "\t\tsusfs_sus_kstat_spoof_show_map_vma(inode, &dev, &ino);\n#endif\n"
        return replace_once(part, anchor,
            anchor + "#ifdef CONFIG_ZEROMOUNT\n"
            "\t\tzeromount_spoof_mmap_metadata(inode, &dev, &ino);\n"
            "#endif\n", "task_mmu maps hook after SUSFS metadata")
    mutate_function(root, rel, "show_map_vma(struct seq_file *m, struct vm_area_struct *vma)", m)


def port_readdir(root: Path) -> None:
    rel = "fs/readdir.c"
    add_include(root, rel, "#include <linux/uaccess.h>\n",
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    # The ZeroMount ABI stores a 64-bit magic offset. Do not hook the
    # 32-bit compat getdents syscall: its d_off cannot represent that cursor.
    specs = [
        ("SYSCALL_DEFINE3(getdents, unsigned int, fd,", "zeromount_inject_dents"),
        ("SYSCALL_DEFINE3(getdents64, unsigned int, fd,", "zeromount_inject_dents64"),
    ]
    for signature, injector in specs:
        def m(part: str, injector: str = injector) -> str:
            if injector in part:
                return part
            part = replace_once(part, "\tint error;\n",
                                "\tint error;\n#ifdef CONFIG_ZEROMOUNT\n\tint initial_count = count;\n\tint pre_inject_count;\n#endif\n",
                                f"{signature} initial_count")
            fdcheck = "\tf = fdget_pos(fd);\n\tif (!f.file)\n\t\treturn -EBADF;\n"
            part = replace_once(part, fdcheck,
                fdcheck + "\n#ifdef CONFIG_ZEROMOUNT\n"
                "\tif (f.file->f_pos >= ZEROMOUNT_MAGIC_POS) {\n"
                "\t\terror = 0;\n"
                "\t\tgoto skip_real_iterate;\n"
                "\t}\n#endif\n", f"{signature} skip real iterate")
            inject = (
                "#ifdef CONFIG_ZEROMOUNT\n"
                "skip_real_iterate:\n"
                "\tif (error >= 0 && !signal_pending(current)) {\n"
                "\t\tpre_inject_count = buf.count;\n"
                f"\t\t{injector}(f.file, (void __user **)&buf.current_dir, &buf.count, &f.file->f_pos);\n"
                "\t\tif (f.file->f_pos >= ZEROMOUNT_MAGIC_POS || buf.count != pre_inject_count) {\n"
                "\t\t\tif (buf.previous)\n"
                "\t\t\t\tput_user(ZEROMOUNT_MAGIC_POS, &buf.previous->d_off);\n"
                "\t\t\terror = initial_count - buf.count;\n"
                "\t\t\tgoto zm_out;\n"
                "\t\t}\n"
                "\t}\n"
                "#endif\n"
            )
            part = replace_once(part, "\tlastdirent = buf.previous;\n",
                                inject + "\tlastdirent = buf.previous;\n",
                                f"{signature} inject dents")
            part = replace_once(part, "\tfdput_pos(f);",
                                "#ifdef CONFIG_ZEROMOUNT\nzm_out:\n#endif\n\tfdput_pos(f);",
                                f"{signature} exit label")
            return part
        mutate_function(root, rel, signature, m)


def port_stat(root: Path) -> None:
    rel = "fs/stat.c"
    add_include(root, rel, "#include <linux/uaccess.h>\n",
                "#include <linux/limits.h>\n#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    helper = r'''
#ifdef CONFIG_ZEROMOUNT
static inline int zeromount_stat_hook(int dfd, const char __user *filename,
				      struct kstat *stat, unsigned int request_mask,
				      int flags)
{
	if (zm_is_recursive() || IS_ERR_OR_NULL(filename))
		return -ENOENT;
	{
		char kname[PATH_MAX];
		long copied = strncpy_from_user(kname, filename, sizeof(kname));
		if (copied > 0 && copied < sizeof(kname) && kname[0] != '/') {
			char *abs_path = zeromount_build_absolute_path(dfd, kname);
			if (abs_path) {
				char *resolved = zeromount_resolve_path(abs_path);
				if (resolved) {
					struct path zm_path;
					int zm_ret;
					zm_enter();
					zm_ret = kern_path(resolved,
						(flags & AT_SYMLINK_NOFOLLOW) ? 0 : LOOKUP_FOLLOW,
						&zm_path);
					zm_exit();
					kfree(resolved);
					kfree(abs_path);
					if (zm_ret == 0) {
						zm_ret = vfs_getattr(&zm_path, stat, request_mask,
							(flags & AT_SYMLINK_NOFOLLOW) ? AT_SYMLINK_NOFOLLOW : 0);
						path_put(&zm_path);
						return zm_ret;
					}
				} else {
					kfree(abs_path);
				}
			}
		}
	}
	return -ENOENT;
}
#endif

'''
    s = read(root, rel)
    if "static inline int zeromount_stat_hook" not in s:
        anchor = "int vfs_statx(int dfd, const char __user *filename, int flags,"
        idx = s.find(anchor)
        if idx < 0:
            raise SystemExit("stat.c: vfs_statx not found")
        s = s[:idx] + helper + s[idx:]
        write(root, rel, s)

    def m(part: str) -> str:
        if "zeromount_stat_hook(dfd" in part:
            return part
        anchor = "\tif (flags & AT_EMPTY_PATH)\n\t\tlookup_flags |= LOOKUP_EMPTY;\n"
        call = (
            "#ifdef CONFIG_ZEROMOUNT\n"
            "\tif (filename) {\n"
            "\t\tint zm_ret = zeromount_stat_hook(dfd, filename, stat, request_mask, flags);\n"
            "\t\tif (zm_ret != -ENOENT)\n"
            "\t\t\treturn zm_ret;\n"
            "\t}\n"
            "#endif\n\n"
        )
        if anchor not in part:
            raise SystemExit("stat.c: vfs_statx flags anchor not found")
        return replace_once(part, anchor, anchor + call, "stat vfs_statx call")
    mutate_function(root, rel, "int vfs_statx(int dfd, const char __user *filename, int flags,", m)


def port_statfs(root: Path) -> None:
    rel = "fs/statfs.c"
    add_include(root, rel, '#include "internal.h"\n',
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    def m(part: str) -> str:
        if "zeromount_spoof_statfs" in part:
            return part
        return replace_once(part, "\t\terror = vfs_statfs(&path, st);\n",
            "\t\terror = vfs_statfs(&path, st);\n"
            "#ifdef CONFIG_ZEROMOUNT\n"
            "\t\tif (!error)\n\t\t\t(void)zeromount_spoof_statfs(pathname, st);\n"
            "#endif\n", "statfs user_statfs hook")
    mutate_function(root, rel, "int user_statfs(const char __user *pathname, struct kstatfs *st)", m)


def port_xattr(root: Path) -> None:
    rel = "fs/xattr.c"
    add_include(root, rel, "#include <linux/uaccess.h>\n",
                "#ifdef CONFIG_ZEROMOUNT\n#include <linux/zeromount.h>\n#endif\n")
    def m(part: str) -> str:
        if "zeromount_spoof_xattr" in part:
            return part
        # Add the local before any executable statement (4.14 builds as GNU89).
        anchor = "\tstruct inode *inode = dentry->d_inode;\n"
        part = replace_once(part, anchor, anchor + "#ifdef CONFIG_ZEROMOUNT\n\tssize_t zm_ret;\n#endif\n",
                            "xattr local")
        anchor2 = "\tconst struct xattr_handler *handler;\n"
        hook = (
            "#ifdef CONFIG_ZEROMOUNT\n"
            "\tzm_ret = zeromount_spoof_xattr(dentry, name, value, size);\n"
            "\tif (zm_ret != -EOPNOTSUPP)\n"
            "\t\treturn zm_ret;\n"
            "#endif\n"
        )
        return replace_once(part, anchor2, anchor2 + hook, "xattr hook")
    mutate_function(root, rel, "vfs_getxattr(struct dentry *dentry, const char *name, void *value, size_t size)", m)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("kernel_root", type=Path)
    ap.add_argument("upstream_patch", type=Path)
    args = ap.parse_args()
    root = args.kernel_root.resolve()
    patch = args.upstream_patch.resolve()

    # Use only the new driver and public header from the pinned upstream patch.
    subprocess.run([
        "git", "apply", "--include=fs/zeromount.c",
        "--include=include/linux/zeromount.h", str(patch)
    ], cwd=root, check=True)

    # The upstream header relied on the GKI include order. Add explicit
    # forward declarations so it is also safe in OPPO's 4.14 include order.
    header = read(root, "include/linux/zeromount.h")
    forwards = ("struct filename;\nstruct file;\nstruct inode;\n"
                "struct dentry;\nstruct kstatfs;\n\n")
    anchor = "#define ZM_BLOOM_BITS"
    if "struct filename;" not in header:
        header = replace_once(header, anchor, forwards + anchor, "header forward declarations")
        write(root, "include/linux/zeromount.h", header)

    port_config_and_build_files(root)
    port_dcache(root)
    port_namei(root)
    port_proc_base(root)
    port_task_mmu(root)
    port_readdir(root)
    port_stat(root)
    port_statfs(root)
    port_xattr(root)

    required = [
        root / "fs/zeromount.c",
        root / "include/linux/zeromount.h",
    ]
    if not all(p.is_file() and p.stat().st_size > 1000 for p in required):
        raise SystemExit("ZeroMount driver/header extraction failed")
    for rel, symbol in [
        ("fs/Makefile", "obj-$(CONFIG_ZEROMOUNT)"),
        ("fs/dcache.c", "zeromount_get_static_vpath"),
        ("fs/namei.c", "zeromount_getname_hook"),
        ("fs/proc/base.c", "zeromount_get_static_vpath"),
        ("fs/proc/task_mmu.c", "zeromount_spoof_mmap_metadata"),
        ("fs/readdir.c", "zeromount_inject_dents64"),
        ("fs/stat.c", "zeromount_stat_hook"),
        ("fs/statfs.c", "zeromount_spoof_statfs"),
        ("fs/xattr.c", "zeromount_spoof_xattr"),
    ]:
        if symbol not in read(root, rel):
            raise SystemExit(f"ZeroMount hook validation failed: {rel}: {symbol}")

    print("ZeroMount 5.10 driver/header imported and VFS hooks adapted to OPPO 4.14 source layout.")
    print("Compile required: this step validates source insertion only, not runtime behavior.")


if __name__ == "__main__":
    main()
