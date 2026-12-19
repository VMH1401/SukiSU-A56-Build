#!/usr/bin/env python3
"""Patch pinned ZeroMount userspace to the exact SUSFS v2.4.0 ABI in A56 Run39."""

from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text()
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count}")
    path.write_text(source.replace(old, new, 1))


def patch_ffi(root: Path) -> None:
    path = root / "src/susfs/ffi.rs"

    replace_once(
        path,
        """/// add_sus_path / add_sus_path_loop
/// C: struct st_susfs_sus_path (main.c:84-89)
#[repr(C)]
#[derive(Clone)]
pub struct StSusfsSusPath {
    pub target_ino: u64,
    pub target_pathname: [u8; SUSFS_MAX_LEN_PATHNAME],
    pub i_uid: u32,
    pub err: i32,
}

/// set_android_data_root_path / set_sdcard_root_path
/// C: struct st_external_dir (main.c:91-96)
#[repr(C)]
#[derive(Clone)]
pub struct StExternalDir {
    pub target_pathname: [u8; SUSFS_MAX_LEN_PATHNAME],
    pub is_inited: u8, // C bool
    pub _pad0: [u8; 3],
    pub cmd: i32,
    pub err: i32,
}
""",
        """/// add_sus_path / add_sus_path_loop
/// SUSFS v2.4.0: char target_pathname[256]; int err;
#[repr(C)]
#[derive(Clone)]
pub struct StSusfsSusPath {
    pub target_pathname: [u8; SUSFS_MAX_LEN_PATHNAME],
    pub err: i32,
}
""",
        "SUSFS v2.4.0 path struct",
    )

    replace_once(
        path,
        """/// add_sus_kstat / update_sus_kstat / add_sus_kstat_statically
/// C: struct st_susfs_sus_kstat (main.c:103-120)
#[repr(C)]
#[derive(Clone)]
pub struct StSusfsSusKstat {
    pub is_statically: u8, // C bool
    pub _pad0: [u8; 7],   // align to 8 for next unsigned long
    pub target_ino: u64,
    pub target_pathname: [u8; SUSFS_MAX_LEN_PATHNAME],
    pub spoofed_ino: u64,
    pub spoofed_dev: u64,
    pub spoofed_nlink: u32,
    pub _pad1: [u8; 4], // align to 8 for long long
    pub spoofed_size: i64,
    pub spoofed_atime_tv_sec: i64,
    pub spoofed_mtime_tv_sec: i64,
    pub spoofed_ctime_tv_sec: i64,
    pub spoofed_atime_tv_nsec: i64,
    pub spoofed_mtime_tv_nsec: i64,
    pub spoofed_ctime_tv_nsec: i64,
    pub spoofed_blksize: u64,
    pub spoofed_blocks: u64,
    pub err: i32,
}
""",
        """// SUSFS v2.4.0 KSTAT_SPOOF_* bits from include/linux/susfs_def.h.
pub(super) const KSTAT_SPOOF_INO: i32 = 1 << 0;
pub(super) const KSTAT_SPOOF_DEV: i32 = 1 << 1;
pub(super) const KSTAT_SPOOF_NLINK: i32 = 1 << 2;
pub(super) const KSTAT_SPOOF_SIZE: i32 = 1 << 3;
pub(super) const KSTAT_SPOOF_ATIME_TV_SEC: i32 = 1 << 4;
pub(super) const KSTAT_SPOOF_ATIME_TV_NSEC: i32 = 1 << 5;
pub(super) const KSTAT_SPOOF_MTIME_TV_SEC: i32 = 1 << 6;
pub(super) const KSTAT_SPOOF_MTIME_TV_NSEC: i32 = 1 << 7;
pub(super) const KSTAT_SPOOF_CTIME_TV_SEC: i32 = 1 << 8;
pub(super) const KSTAT_SPOOF_CTIME_TV_NSEC: i32 = 1 << 9;
pub(super) const KSTAT_SPOOF_BLOCKS: i32 = 1 << 10;
pub(super) const KSTAT_SPOOF_BLKSIZE: i32 = 1 << 11;
pub(super) const KSTAT_SPOOF_ALL: i32 = (1 << 12) - 1;

/// add_sus_kstat / update_sus_kstat / add_sus_kstat_statically
/// Matches SUSFS v2.4.0 include/linux/susfs_def.h on AArch64 LP64.
#[repr(C)]
#[derive(Clone)]
pub struct StSusfsSusKstat {
    pub is_statically: u8,
    pub _pad0: [u8; 7],
    pub target_ino: u64,
    pub target_pathname: [u8; SUSFS_MAX_LEN_PATHNAME],
    pub spoofed_ino: u64,
    pub spoofed_dev: u64,
    pub spoofed_nlink: u32,
    pub _pad1: [u8; 4],
    pub spoofed_size: i64,
    pub spoofed_atime_tv_sec: i64,
    pub spoofed_atime_tv_nsec: u64,
    pub spoofed_mtime_tv_sec: i64,
    pub spoofed_mtime_tv_nsec: u64,
    pub spoofed_ctime_tv_sec: i64,
    pub spoofed_ctime_tv_nsec: u64,
    pub spoofed_blocks: i64,
    pub spoofed_blksize: i64,
    pub flags: i32,
    pub err: i32,
}
""",
        "SUSFS v2.4.0 kstat struct",
    )

    replace_once(
        path,
        """    #[test]
    fn sus_path_layout() {
        // C: unsigned long (8) + char[256] + unsigned int (4) + int (4) = 272
        assert_eq!(mem::size_of::<StSusfsSusPath>(), 272);
        assert_eq!(mem::offset_of!(StSusfsSusPath, target_ino), 0);
        assert_eq!(mem::offset_of!(StSusfsSusPath, target_pathname), 8);
        assert_eq!(mem::offset_of!(StSusfsSusPath, i_uid), 264);
        assert_eq!(mem::offset_of!(StSusfsSusPath, err), 268);
    }

    #[test]
    fn sus_kstat_layout() {
        // C: bool(1) + pad(7) + ulong(8) + char[256] + ulong(8) + ulong(8)
        //    + uint(4) + pad(4) + llong(8)*7 + ulong(8) + ullong(8) + int(4) + pad(4) = 376
        assert_eq!(mem::size_of::<StSusfsSusKstat>(), 376);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, is_statically), 0);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, target_ino), 8);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, target_pathname), 16);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_ino), 272);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_dev), 280);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_nlink), 288);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_size), 296);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_atime_tv_sec), 304);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_blksize), 352);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_blocks), 360);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, err), 368);
    }
""",
        """    #[test]
    fn sus_path_layout() {
        // SUSFS v2.4.0: char[256] + int err = 260 bytes.
        assert_eq!(mem::size_of::<StSusfsSusPath>(), 260);
        assert_eq!(mem::offset_of!(StSusfsSusPath, target_pathname), 0);
        assert_eq!(mem::offset_of!(StSusfsSusPath, err), 256);
    }

    #[test]
    fn sus_kstat_layout() {
        // AArch64 SUSFS v2.4.0: flags at 368, err at 372, total 376 bytes.
        assert_eq!(mem::size_of::<StSusfsSusKstat>(), 376);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, is_statically), 0);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, target_ino), 8);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, target_pathname), 16);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_ino), 272);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_dev), 280);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_nlink), 288);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_size), 296);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_atime_tv_sec), 304);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_atime_tv_nsec), 312);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_mtime_tv_sec), 320);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_mtime_tv_nsec), 328);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_ctime_tv_sec), 336);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_ctime_tv_nsec), 344);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_blocks), 352);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, spoofed_blksize), 360);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, flags), 368);
        assert_eq!(mem::offset_of!(StSusfsSusKstat, err), 372);
        assert_eq!(KSTAT_SPOOF_INO, 1);
        assert_eq!(KSTAT_SPOOF_DEV, 2);
        assert_eq!(KSTAT_SPOOF_NLINK, 4);
        assert_eq!(KSTAT_SPOOF_SIZE, 8);
        assert_eq!(KSTAT_SPOOF_BLOCKS, 1024);
        assert_eq!(KSTAT_SPOOF_BLKSIZE, 2048);
        assert_eq!(KSTAT_SPOOF_ALL, 4095);
    }
""",
        "SUSFS v2.4.0 layout tests",
    )


def patch_susfs_client(root: Path) -> None:
    path = root / "src/susfs/mod.rs"

    replace_once(
        path,
        """    pub fn add_sus_path(&self, path: &str) -> Result<()> {
        self.ensure_available()?;
        let meta = fs::metadata(path)
            .with_context(|| format!("stat failed for '{path}'"))?;

        let mut info = StSusfsSusPath {
            target_ino: meta.ino(),
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            i_uid: meta.uid(),
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::AddSusPath, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "add_sus_path")
    }

    pub fn add_sus_path_loop(&self, path: &str) -> Result<()> {
        self.ensure_available()?;
        let meta = fs::metadata(path)
            .with_context(|| format!("stat failed for '{path}'"))?;

        let mut info = StSusfsSusPath {
            target_ino: meta.ino(),
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            i_uid: meta.uid(),
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::AddSusPathLoop, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "add_sus_path_loop")
    }
""",
        """    pub fn add_sus_path(&self, path: &str) -> Result<()> {
        self.ensure_available()?;

        let mut info = StSusfsSusPath {
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::AddSusPath, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "add_sus_path")
    }

    pub fn add_sus_path_loop(&self, path: &str) -> Result<()> {
        self.ensure_available()?;

        let mut info = StSusfsSusPath {
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::AddSusPathLoop, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "add_sus_path_loop")
    }
""",
        "SUSFS v2.4.0 path supercalls",
    )

    replace_once(
        path,
        """    pub fn set_android_data_root_path(&self, path: &str) -> Result<()> {
        self.ensure_available()?;
        let mut info = StExternalDir {
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            is_inited: 0,
            _pad0: [0; 3],
            cmd: SusfsCommand::SetAndroidDataRootPath as i32,
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::SetAndroidDataRootPath, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "set_android_data_root_path")
    }

    pub fn set_sdcard_root_path(&self, path: &str) -> Result<()> {
        self.ensure_available()?;
        let mut info = StExternalDir {
            target_pathname: [0u8; SUSFS_MAX_LEN_PATHNAME],
            is_inited: 0,
            _pad0: [0; 3],
            cmd: SusfsCommand::SetSdcardRootPath as i32,
            err: ERR_CMD_NOT_SUPPORTED,
        };
        copy_path_to_buf(&mut info.target_pathname, path);

        self.do_supercall(SusfsCommand::SetSdcardRootPath, &mut info as *mut _ as *mut u8)?;
        check_err(info.err, "set_sdcard_root_path")
    }

""",
        "",
        "remove deprecated SUSFS external-root commands",
    )

    replace_once(
        path,
        "        info.spoofed_blocks = meta.blocks();",
        "        info.spoofed_blocks = meta.blocks() as i64;",
        "cast v2.4.0 signed long long blocks",
    )

    replace_once(
        path,
        """        spoofed_size: 0,
        spoofed_atime_tv_sec: 0,
        spoofed_mtime_tv_sec: 0,
        spoofed_ctime_tv_sec: 0,
        spoofed_atime_tv_nsec: 0,
        spoofed_mtime_tv_nsec: 0,
        spoofed_ctime_tv_nsec: 0,
        spoofed_blksize: 0,
        spoofed_blocks: 0,
        err: 0,
""",
        """        spoofed_size: 0,
        spoofed_atime_tv_sec: 0,
        spoofed_atime_tv_nsec: 0,
        spoofed_mtime_tv_sec: 0,
        spoofed_mtime_tv_nsec: 0,
        spoofed_ctime_tv_sec: 0,
        spoofed_ctime_tv_nsec: 0,
        spoofed_blocks: 0,
        spoofed_blksize: 0,
        flags: 0,
        err: 0,
""",
        "zeroed kstat v2.4.0 fields",
    )

    replace_once(
        path,
        """    info.spoofed_size = meta.size() as i64;
    info.spoofed_atime_tv_sec = meta.atime();
    info.spoofed_mtime_tv_sec = meta.mtime();
    info.spoofed_ctime_tv_sec = meta.ctime();
    info.spoofed_atime_tv_nsec = meta.atime_nsec();
    info.spoofed_mtime_tv_nsec = meta.mtime_nsec();
    info.spoofed_ctime_tv_nsec = meta.ctime_nsec();
    info.spoofed_blksize = meta.blksize();
    info.spoofed_blocks = meta.blocks();
""",
        """    info.spoofed_size = meta.size() as i64;
    info.spoofed_atime_tv_sec = meta.atime();
    info.spoofed_atime_tv_nsec = meta.atime_nsec() as u64;
    info.spoofed_mtime_tv_sec = meta.mtime();
    info.spoofed_mtime_tv_nsec = meta.mtime_nsec() as u64;
    info.spoofed_ctime_tv_sec = meta.ctime();
    info.spoofed_ctime_tv_nsec = meta.ctime_nsec() as u64;
    info.spoofed_blocks = meta.blocks() as i64;
    info.spoofed_blksize = meta.blksize() as i64;
    info.flags = KSTAT_SPOOF_ALL;
""",
        "copy metadata to v2.4.0 kstat",
    )

    replace_once(
        path,
        """    info.spoofed_ino = spoof.ino.unwrap_or(meta.ino());
    info.spoofed_dev = spoof.dev.unwrap_or(meta.dev());
    info.spoofed_nlink = spoof.nlink.unwrap_or(meta.nlink() as u32);
    info.spoofed_size = spoof.size.unwrap_or(meta.size() as i64);
    info.spoofed_atime_tv_sec = spoof.atime_sec.unwrap_or(meta.atime());
    info.spoofed_mtime_tv_sec = spoof.mtime_sec.unwrap_or(meta.mtime());
    info.spoofed_ctime_tv_sec = spoof.ctime_sec.unwrap_or(meta.ctime());
    info.spoofed_atime_tv_nsec = spoof.atime_nsec.unwrap_or(meta.atime_nsec());
    info.spoofed_mtime_tv_nsec = spoof.mtime_nsec.unwrap_or(meta.mtime_nsec());
    info.spoofed_ctime_tv_nsec = spoof.ctime_nsec.unwrap_or(meta.ctime_nsec());
    info.spoofed_blksize = spoof.blksize.unwrap_or(meta.blksize());
    info.spoofed_blocks = spoof.blocks.unwrap_or(meta.blocks());
""",
        """    info.spoofed_ino = spoof.ino.unwrap_or(meta.ino());
    info.spoofed_dev = spoof.dev.unwrap_or(meta.dev());
    info.spoofed_nlink = spoof.nlink.unwrap_or(meta.nlink() as u32);
    info.spoofed_size = spoof.size.unwrap_or(meta.size() as i64);
    info.spoofed_atime_tv_sec = spoof.atime_sec.unwrap_or(meta.atime());
    info.spoofed_atime_tv_nsec = spoof.atime_nsec.unwrap_or(meta.atime_nsec()) as u64;
    info.spoofed_mtime_tv_sec = spoof.mtime_sec.unwrap_or(meta.mtime());
    info.spoofed_mtime_tv_nsec = spoof.mtime_nsec.unwrap_or(meta.mtime_nsec()) as u64;
    info.spoofed_ctime_tv_sec = spoof.ctime_sec.unwrap_or(meta.ctime());
    info.spoofed_ctime_tv_nsec = spoof.ctime_nsec.unwrap_or(meta.ctime_nsec()) as u64;
    info.spoofed_blocks = spoof.blocks.unwrap_or(meta.blocks()) as i64;
    info.spoofed_blksize = spoof.blksize.unwrap_or(meta.blksize()) as i64;

    info.flags = 0;
    if spoof.ino.is_some() { info.flags |= KSTAT_SPOOF_INO; }
    if spoof.dev.is_some() { info.flags |= KSTAT_SPOOF_DEV; }
    if spoof.nlink.is_some() { info.flags |= KSTAT_SPOOF_NLINK; }
    if spoof.size.is_some() { info.flags |= KSTAT_SPOOF_SIZE; }
    if spoof.atime_sec.is_some() { info.flags |= KSTAT_SPOOF_ATIME_TV_SEC; }
    if spoof.atime_nsec.is_some() { info.flags |= KSTAT_SPOOF_ATIME_TV_NSEC; }
    if spoof.mtime_sec.is_some() { info.flags |= KSTAT_SPOOF_MTIME_TV_SEC; }
    if spoof.mtime_nsec.is_some() { info.flags |= KSTAT_SPOOF_MTIME_TV_NSEC; }
    if spoof.ctime_sec.is_some() { info.flags |= KSTAT_SPOOF_CTIME_TV_SEC; }
    if spoof.ctime_nsec.is_some() { info.flags |= KSTAT_SPOOF_CTIME_TV_NSEC; }
    if spoof.blocks.is_some() { info.flags |= KSTAT_SPOOF_BLOCKS; }
    if spoof.blksize.is_some() { info.flags |= KSTAT_SPOOF_BLKSIZE; }
""",
        "set KSTAT_SPOOF_* flags from supplied values",
    )


def patch_vold_handler(root: Path) -> None:
    path = root / "src/cli/handlers.rs"
    replace_once(
        path,
        """    // Root paths must be set before add_sus_path works (susfs v1.5.8+)
    if let Err(e) = client.set_sdcard_root_path("/sdcard") {
        tracing::warn!("vold_app_data: set_sdcard_root_path failed: {e}");
    }
    if let Err(e) = client.set_android_data_root_path("/sdcard/Android/data") {
        tracing::warn!("vold_app_data: set_android_data_root_path failed: {e}");
    }
    let count = crate::susfs::brene::emulate_vold_app_data(&client, config.brene.vold_use_path_loop);
""",
        """    // SUSFS v2.4.0 deprecates the external-root supercalls. Path hiding
    // resolves the supplied pathname directly, so do not issue those commands.
    let count = crate::susfs::brene::emulate_vold_app_data(&client, config.brene.vold_use_path_loop);
""",
        "remove deprecated root-path supercalls from boot handler",
    )


def patch_versions(root: Path) -> None:
    replace_once(
        root / "Cargo.toml",
        'version = "2.0.216-dev"',
        'version = "2.0.217-a56"',
        "Cargo version",
    )
    replace_once(
        root / "module/module.prop",
        "version=v2.0.216-dev",
        "version=v2.0.217-a56",
        "module version",
    )
    replace_once(
        root / "module/module.prop",
        "versionCode=20216",
        "versionCode=20217",
        "module versionCode",
    )


def verify(root: Path) -> None:
    ffi = (root / "src/susfs/ffi.rs").read_text()
    client = (root / "src/susfs/mod.rs").read_text()
    handler = (root / "src/cli/handlers.rs").read_text()

    required = [
        "pub struct StSusfsSusPath {",
        "pub struct StSusfsSusKstat {",
        "pub spoofed_atime_tv_nsec: u64,",
        "pub spoofed_blocks: i64,",
        "pub flags: i32,",
        "mem::offset_of!(StSusfsSusPath, err), 256",
        "mem::offset_of!(StSusfsSusKstat, flags), 368",
        "mem::offset_of!(StSusfsSusKstat, err), 372",
        "info.flags = KSTAT_SPOOF_ALL;",
        "if spoof.ino.is_some() { info.flags |= KSTAT_SPOOF_INO; }",
    ]
    missing = [needle for needle in required if needle not in ffi + client]
    if missing:
        raise SystemExit("Run40 ABI verification failed, missing: " + ", ".join(missing))

    if "pub struct StExternalDir" in ffi:
        raise SystemExit("deprecated StExternalDir FFI struct remains")
    if "set_sdcard_root_path(" in client or "set_android_data_root_path(" in client:
        raise SystemExit("deprecated SUSFS root-path methods remain")
    if "set_sdcard_root_path(" in handler or "set_android_data_root_path(" in handler:
        raise SystemExit("deprecated SUSFS root-path calls remain")
    if "target_ino: meta.ino()" in client or "i_uid: meta.uid()" in client:
        raise SystemExit("old SUSFS v1 path ABI fields remain")
    print("Run40 ABI patch applied and static source checks passed.")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_zeromount_susfs24.py <zeromount-source-dir>")
    root = Path(sys.argv[1]).resolve()
    for rel in ("Cargo.toml", "src/susfs/ffi.rs", "src/susfs/mod.rs", "src/cli/handlers.rs", "module/module.prop"):
        if not (root / rel).is_file():
            raise SystemExit(f"missing expected ZeroMount source file: {rel}")

    patch_ffi(root)
    patch_susfs_client(root)
    patch_vold_handler(root)
    patch_versions(root)
    verify(root)


if __name__ == "__main__":
    main()
