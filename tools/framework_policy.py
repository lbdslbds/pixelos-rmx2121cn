"""Prepare the 37.0 framework policy for an offline compile with API 31 vendor."""
from pathlib import Path
import argparse
import hashlib
import json
import re

GENFS = re.compile(r'^\(genfscon\s+(\S+)\s+("[^"]+"|\S+)\s+\(u object_r (\S+) ')
# These labels are already declared by the RMX2121CN vendor policy.
OVERLAPS = {
    ("fuseblk", "/"): ("fuseblk", "fuseblk"),
    ("iso9660", "/"): ("iso9660", "iso9660"),
    ("proc", "/cpu/alignment"): ("proc_cpu_alignment", "proc_cpu_alignment"),
    ("proc", "/sys/vm/dirty_writeback_centisecs"): ("proc_dirty", "proc_vm_dirty"),
    ("proc", "/sys/vm/watermark_boost_factor"): ("proc_watermark_boost_factor",) * 2,
    ("proc", "/sys/vm/watermark_scale_factor"): ("proc_watermark_scale_factor",) * 2,
    ("sysfs", "/devices/virtual/timed_output/vibrator"): ("sysfs_vibrator",) * 2,
}


def rules(text):
    for line in text.splitlines():
        m = GENFS.match(line)
        if m:
            yield (m[1], m[2].strip('"')), (m[3], line)


def prepare(meta, vendor, out):
    vendor_rules = dict(rules((vendor / "etc/selinux/vendor_sepolicy.cil").read_text()))
    caps = {"netlink_xperm", "functionfs_seclabel"}
    changes = []
    seen = set()
    for sub, name in [("system/system", "plat"), ("system_ext", "system_ext")]:
        rel = Path(sub) / "etc/selinux"
        cil = name + "_sepolicy.cil"
        text = (meta / rel / cil).read_text()
        remove = set()
        for key, (label, line) in rules(text):
            if key not in vendor_rules:
                continue
            existing = vendor_rules[key][0]
            if OVERLAPS.get(key) != (label, existing):
                raise ValueError(f"Unreviewed genfs overlap at {key}")
            seen.add(key)
            remove.add(line)
            changes.append({"fs": key[0], "path": key[1], "source": label, "retained": existing})
        if name == "plat":
            # Capabilities absent from the target kernel. Leave TE and neverallow rules intact.
            for cap in caps:
                line = "(policycap " + cap + ")"
                if text.count(line) != 1:
                    raise ValueError(cap)
                remove.add(line)
        data = "".join(line for line in text.splitlines(True) if line.strip() not in remove).encode()
        (out / rel).mkdir(parents=True, exist_ok=True)
        (out / rel / cil).write_bytes(data)
        h = hashlib.sha256(data)
        for suffix in (".cil", ".compat.cil"):
            p = meta / rel / "mapping" / ("31.0" + suffix)
            if p.exists():
                h.update(p.read_bytes())
        (out / rel / (name + "_sepolicy_and_mapping.sha256")).write_bytes(h.hexdigest().encode() + b"\n")
    if seen != set(OVERLAPS):
        raise ValueError("Expected the reviewed PixelOS nemo and vendor policy pair")
    return {"vendor_genfs": changes, "unsupported_policycaps": sorted(caps)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("meta", "vendor", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(**vars(args)), indent=2))
