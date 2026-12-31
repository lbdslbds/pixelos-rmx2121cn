"""Extract a fixed PixelOS BLOCK OTA. Ignore all firmware and boot partitions."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

import brotli

# PixelOS-AOSP/official_devices @ 66b146bcbee4bc913efcf73ef135f9fcae8889f9, API/updater/nemo.json
ZIP_HASH = "4a5aa92062f359aefb157170c20d68c860ea37c09bc8577bc581d7469198bb40"
SIZES = {"system": 1198927872, "system_ext": 667779072, "product": 2962284544}
BLOCK = 4096


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ranges(text, size):
    lines = text.splitlines()
    if lines[:4] != ["4", str(size // BLOCK), "0", "0"]:
        raise ValueError("Unrecognized OTA transfer list")
    spans = []
    for line in lines[4:]:
        op, args = line.split()
        n, *values = map(int, args.split(","))
        if op != "new" or n != len(values) or n % 2:
            raise ValueError("Only full OTA new ranges are supported")
        spans.extend(zip(values[::2], values[1::2]))
    end = 0
    for a, b in sorted(spans):
        if a != end or a >= b or b > size // BLOCK:
            raise ValueError("Bad or overlapping transfer range")
        end = b
    if end * BLOCK != size:
        raise ValueError("Incomplete transfer ranges")
    return spans


def extract(ota, dst, name, size):
    spans = iter(ranges(ota.read(name + ".transfer.list").decode("ascii"), size))
    dst.mkdir(parents=True, exist_ok=True)
    final = dst / (name + ".img")
    if final.exists():
        raise FileExistsError(final)
    tmp = dst / (name + ".img.part")
    decoder = brotli.Decompressor()
    remaining = total = 0
    with ota.open(name + ".new.dat.br") as packed, tmp.open("wb") as out:
        while chunk := packed.read(65536):
            data = memoryview(decoder.process(chunk))
            while data:
                if not remaining:
                    start, end = next(spans)
                    out.seek(BLOCK * start)
                    remaining = BLOCK * (end - start)
                count = min(len(data), remaining)
                out.write(data[:count])
                total += count
                data = data[count:]
                remaining -= count
        if not decoder.is_finished() or total != size or remaining:
            raise ValueError("Incomplete Brotli stream")
    with tmp.open("rb") as f:
        f.seek(1024)
        header = f.read(64)
        fs = ("erofs" if header[:4] == b"\xe2\xe1\xf5\xe0" else
              "ext4" if header[56:58] == b"\x53\xef" else None)
        if not fs:
            raise ValueError(f"Unknown filesystem in {name}")
    digest = sha(tmp)
    tmp.rename(final)
    print(name, fs, size, digest, flush=True)
    return {"fs": fs, "size": size, "sha256": digest}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("zip", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    if args.zip.stat().st_size != 2699636187 or sha(args.zip) != ZIP_HASH:
        raise ValueError("Unexpected OTA. Verify official nemo 20261114-0259 checksum.")
    with zipfile.ZipFile(args.zip) as ota:
        metadata = ota.read("META-INF/com/android/metadata").decode("ascii")
        if not re.search("^post-sdk-level=37$", metadata, re.M):
            raise ValueError("Expected Android 17")
        images = {k: extract(ota, args.dest, k, v) for k, v in SIZES.items()}
    (args.dest / "framework.json").write_text(json.dumps(
        {"source_sha256": ZIP_HASH, "images": images}, indent=2) + "\n")


if __name__ == "__main__":
    main()
