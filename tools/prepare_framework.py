"""Build an offline framework overlay. Only process the pinned nemo 37.0 build."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import shutil

from framework_policy import prepare

EXTRA = {
    "system/system/apex/com.android.vndk.v31.apex":
        "43541ef350045e6869fd1db6992beef99031e687c8906885b1f614b41ef8fdc6",
    "system/system/etc/vintf/compatibility_matrix.4.xml":
        "1687b40c3c025508f27359f8773f580c019d37ee85b0cd25286380e0cebb0da5",
}
DISCARD = {
    "system_ext": ["priv-app/Updater/Updater.apk", "priv-app/Updater/oat/arm64/Updater.odex",
                   "priv-app/Updater/oat/arm64/Updater.vdex"],
    "product": ["overlay/CarrierConfigOverlayNemo.apk",
                "overlay/Updater__custom_nemo__auto_generated_rro_product.apk",
                "overlay/framework-res__custom_nemo__auto_generated_rro_product.apk",
                "overlay/SystemUI__custom_nemo__auto_generated_rro_product.apk"],
}
PROPS = ["system/system/build.prop", "system_ext/etc/build.prop", "product/etc/build.prop"]


def edit_props(text):
    result = []
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key == "ro.bpf.kver_override":
            # The donor's 5.10.247 override would select programs for the wrong kernel.
            continue
        if sep and key.endswith(".build.fingerprint"):
            value = "realme/custom_RMX2121CN/RMX2121CN:17/CP2A.260605.016/1794624952:user/dev-keys"
        elif key == "net.pixelos.build_type":
            value = "unofficial"
        elif key == "ro.custom.version":
            value = "PixelOS_RMX2121CN-17.0-OFFLINE"
        elif not line.startswith("#"):
            value = value.replace("RMX2001L1", "RMX2121").replace("nemo", "RMX2121CN")
        result.append(key + sep + value)
    new = "\n".join(result) + "\n"
    if re.search(r"^(?!#).*(?:nemo|RMX2001|ro\.bpf\.kver_override)", new, re.M):
        raise ValueError("Unexpected residual donor property")
    return new


def generate(meta, hardware, out):
    manifest = {}
    policy = prepare(meta, hardware / "vendor", out)
    for name, expected in EXTRA.items():
        src = hardware / name
        with src.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise ValueError("Wrong VNDK or FCM input: " + name)
        dst = out / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    for path in PROPS:
        src = (meta / path).read_text()
        if "CP2A.260605.016" not in src or "nemo" not in src:
            raise ValueError("Unexpected framework input")
        dst = out / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(edit_props(src), newline="\n")
    for file in sorted(out.rglob("*")):
        if file.is_file():
            name = file.relative_to(out).as_posix()
            if name not in EXTRA and name not in PROPS and not name.endswith((
                    "_sepolicy.cil", "_sepolicy_and_mapping.sha256")):
                raise ValueError(name)
            manifest[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    return {"overlay": manifest, "exclude": DISCARD, "policy_changes": policy,
            "state": "offline-lab-only", "ota_enabled": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for item in ("meta", "hardware", "out"):
        parser.add_argument(item, type=Path)
    print(json.dumps(generate(**vars(parser.parse_args())), indent=2))
