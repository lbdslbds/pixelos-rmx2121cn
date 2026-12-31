"""Check Android loader policy records and executable BPF sections, offline."""
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile


def check(file, branch):
    # 17.0 stores the map key/value/entry sizes inline. QPR2 changed its ABI.
    map_bytes = {"17.0": 192, "17-qpr2": 180}[branch]
    with file.open("rb") as stream:
        elf = ELFFile(stream)
        if elf.header.e_machine != "EM_BPF" or not elf.little_endian:
            raise ValueError(f"Not little-endian BPF: {file}")
        if not elf.get_section_by_name(".BTF"):
            raise ValueError(f"No BTF metadata: {file}")
        records = {}
        maps = set()
        for sym in elf.get_section_by_name(".symtab").iter_symbols():
            if not isinstance(sym["st_shndx"], int) or not sym.name.endswith("_def"):
                continue
            sec = elf.get_section(sym["st_shndx"])
            if sec.name == ".android_maps":
                if sym["st_size"] != map_bytes:
                    raise ValueError(f"Unexpected map size for {sym.name}")
                maps.add(sym.name)
            if sec.name != ".android_progs":
                continue
            if sym["st_size"] != 180:
                raise ValueError(f"Unexpected record size for {sym.name}")
            lo, hi, api, end = struct.unpack_from("<II4xii", sec.data(), sym["st_value"] + 16)
            records[sym.name] = (lo, hi, api, end)
        if file.name == "test.o":
            # The platform test file declares five maps and no program.
            expected = {"tether_downstream6_map_def", "tether2_downstream6_map_def",
                        "tether3_downstream6_map_def", "kernel_stats_map_def", "bitmap_def"}
            if maps != expected or records:
                raise ValueError(f"Unexpected test declarations: {maps}, {records}")
        elif not records:
            raise ValueError(f"No Android BPF programs in {file}")
        if file.name == "netd.o":
            for direction in ("ingress", "egress"):
                key = direction + "_stats_4_9_t_def"
                if records.get(key) != (0x04090000, 0x04130000, 3300, 3800):
                    raise ValueError(f"Legacy program window mismatch: {key}, {records}")
                fn = elf.get_section_by_name(".symtab").get_symbol_by_name(key[:-4])
                if not fn or not fn[0]["st_size"] or not elf.get_section(fn[0]["st_shndx"])["sh_flags"] & 4:
                    raise ValueError(f"Missing executable code for {key}")
        matrix = {}
        for level in (3700, 3710, 3720):
            active = sorted(k for k, (lo, hi, api, end) in records.items()
                            if lo <= 0x040e00ba < hi and api <= level < end)
            if file.name == "netd.o":
                for direction in ("ingress", "egress"):
                    chosen = [k for k in active if k.startswith(direction + "_stats_")]
                    if chosen != [direction + "_stats_4_9_t_def"]:
                        raise ValueError(f"Ambiguous program selection: {chosen}")
            matrix[level] = active
        return {"map_record_bytes": map_bytes, "maps": len(maps),
                "records": len(records), "selected_on_4.14.186": matrix}


if __name__ == "__main__":
    print(json.dumps({Path(name).name: check(Path(name), sys.argv[1])
                      for name in sys.argv[2:]}, indent=2))
