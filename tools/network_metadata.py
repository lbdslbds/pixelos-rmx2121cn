"""Use the 17.0 CI program declarations on the pinned device port's original BPF ELF files."""
import argparse
import hashlib
import io
import struct
from pathlib import Path
from elftools.elf.elffile import ELFFile

ORIGINAL = {
    "netd.o": "58adab6ebe0cb26af4b451a8f8babba817e49d93a10fa054953447a50830021f",
    "netd@funcs.o": "1403edf995971c6a0ba63f0d384ee64eb9756579f7693492236e06ae41728cb4",
}
STATS = {"ingress_stats_4_9_t_def", "egress_stats_4_9_t_def"}


def sections(blob):
    elf = ELFFile(io.BytesIO(blob))
    if elf.header.e_machine != "EM_BPF" or not elf.little_endian:
        raise ValueError("Expected a little-endian BPF object")
    maps = elf.get_section_by_name(".android_maps").data()
    progs = elf.get_section_by_name(".android_progs")
    if len(maps) != 35 * 192 or progs["sh_size"] != 50 * 180:
        raise ValueError("This build requires the PixelOS 17.0 map and program ABI")
    at = {}
    for sym in elf.get_section_by_name(".symtab").iter_symbols():
        if sym.name in STATS:
            if sym["st_size"] != 180 or elf.get_section(sym["st_shndx"]).name != progs.name:
                raise ValueError(sym.name)
            at[sym.name] = sym["st_value"]
    if set(at) != STATS or len(set(at.values())) != 2:
        raise ValueError("Expected separate ingress and egress descriptors")
    return maps, progs.data(), progs["sh_offset"], at


def integrate(original, compiled):
    maps, before, offset, positions = sections(original)
    new_maps, after, _, new_positions = sections(compiled)
    if maps != new_maps or positions != new_positions:
        raise ValueError("Map or symbol mismatch")
    result = bytearray(original)
    for pos in positions.values():
        old = struct.unpack_from("<II4xII", before, pos + 16)
        if old != (0x04090000, 0x04130000, 3300, 3500):
            raise ValueError("Source descriptor mismatch")
        if struct.unpack_from("<I", after, pos + 32) != (3800,):
            raise ValueError("Wrong build or branch")
        field = pos + 32
        result[offset + field:offset + field + 4] = after[field:field + 4]
    if result[offset:offset + len(before)] != after:
        raise ValueError("Unreviewed changes to other BPF metadata")
    if original[:offset] != result[:offset] or original[offset+len(before):] != result[offset+len(before):]:
        raise ValueError("Unexpected modification outside the program table")
    return bytes(result)


def self_test(blob):
    _, records, offset, positions = sections(blob)
    old = bytearray(blob)
    for pos in positions.values():
        struct.pack_into("<I", old, offset + pos + 32, 3500)
    if integrate(old, blob) != blob:
        raise ValueError("Round trip failed")
    broken = bytearray(blob)
    broken[offset + len(records) - 1] ^= 1
    try:
        integrate(old, broken)
    except ValueError as exc:
        if "Unreviewed changes" in str(exc):
            return
        raise
    raise ValueError("Unexpected metadata accepted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiled_netd", type=Path)
    parser.add_argument("--original", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    compiled = args.compiled_netd.read_bytes()
    self_test(compiled)
    if args.original or args.out:
        if not (args.original and args.out) or args.out.exists():
            parser.error("Provide --original and a new --out directory")
        results = {}
        for name, digest in ORIGINAL.items():
            raw = (args.original / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Unexpected original {name}")
            results[name] = integrate(raw, compiled)
        args.out.mkdir(parents=True)
        for name, blob in results.items():
            (args.out / name).write_bytes(blob)
            print(hashlib.sha256(blob).hexdigest(), name)
