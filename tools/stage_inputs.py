"""Extract the tested 4.14 kernel/DTB and stage only the four pinned local inputs."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import struct
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "device/realme/RMX2121CN/inputs.json").read_text())
TARGET = "vendor/realme/RMX2121CN/prebuilt"


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def require(condition, text):
    if not condition:
        raise ValueError(text)


def extract(boot):
    require(boot.stat().st_size == 33554432 and digest(boot) == LOCK["boot.img"],
            "Expected verified RMX2121CN ALPHA5 boot (not stock, recovery, or 6.18)")
    blob = boot.read_bytes()
    require(blob[:8] == b"ANDROID!", "Boot magic")
    k, ka, r, ra, second, sa, tags, page, version, _ = struct.unpack_from("<10I", blob, 8)
    dtbo, _, header, size, addr = struct.unpack_from("<IQIIQ", blob, 1632)
    require((version, page, header, second, dtbo) == (2, 2048, 1660, 0, 0), "Boot v2 layout")
    require((ka, ra, sa, tags, addr) == (0x40080000, 0x47c80000, 0, 0x4bc80000, 0x4bc80000),
            "Unexpected load addresses")
    start = page + sum((n + page - 1) // page * page for n in (k, r))
    dtb = blob[start:start + size]
    kernel = blob[page:page + k]
    image = gzip.decompress(kernel)
    require(image[56:60] == b"ARMd" and b"Linux version 4.14.186+ " in image, "Kernel release")
    # The bootloader consumes a one-entry DT table, including its 64-byte wrapper.
    require(struct.unpack_from(">8I", dtb) == (0xd7b7ab1e, size, 32, 32, 1, 32, page, 0),
            "Expected MTK boot DT table")
    length, offset = struct.unpack_from(">II", dtb, 32)
    require(offset + length == size and struct.unpack_from(">II", dtb, offset) ==
            (0xd00dfeed, length), "Expected a complete FDT in the table")
    for name, data in (("Image.gz", kernel), ("Image", image), ("dtb/mt6885.dtb", dtb)):
        require(hashlib.sha256(data).hexdigest() == LOCK[name], f"Digest mismatch: {name}")
    return {"Image.gz": kernel, "dtb/mt6885.dtb": dtb}


def stage(boot, dtbo, vendor, odm, tree):
    parts = extract(boot)
    extra = {"dtbo.img": dtbo, "vendor.img": vendor, "odm.img": odm}
    dst = tree / TARGET
    require(not dst.exists(), "Inputs already staged. Use a fresh tree or verify the existing inputs.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as folder:
        temp = Path(folder) / "prebuilt"
        (temp / "dtb").mkdir(parents=True)
        for name, data in parts.items():
            (temp / name).write_bytes(data)
        for name, src in extra.items():
            require(digest(src) == LOCK[name], f"Digest mismatch: {name}")
            shutil.copyfile(src, temp / name)
        result = verify(temp)
        temp.rename(dst)
    return result


def verify(folder):
    record = {}
    for name, expected in LOCK.items():
        if name in ("boot.img", "Image"):
            continue
        p = folder / name
        require(p.is_file() and not p.is_symlink() and digest(p) == expected, f"Check failed: {name}")
        record[name] = {"bytes": p.stat().st_size, "sha256": expected}
    return record


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", type=Path, required=True, help="Root of a private staging tree")
    ap.add_argument("--verify", action="store_true")
    for n in ("boot", "dtbo", "vendor", "odm"):
        ap.add_argument("--" + n, type=Path)
    ns = ap.parse_args()
    if ns.verify:
        summary = verify(ns.tree / TARGET)
    else:
        if not all((ns.boot, ns.dtbo, ns.vendor, ns.odm)):
            ap.error("Provide --boot --dtbo --vendor --odm")
        summary = stage(ns.boot, ns.dtbo, ns.vendor, ns.odm, ns.tree)
    print(json.dumps(summary, indent=2))
