"""Fetch just the PixelOS repositories used by the component build."""
import concurrent.futures
import json
import pathlib
import sys
import subprocess
import time
import xml.etree.ElementTree as ET

root = pathlib.Path(__file__).resolve().parents[1]
lock = json.loads((root / sys.argv[1]).read_text())


def fetch(entry):
    path, (repo, rev) = entry
    target = root / "sources" / path
    target.mkdir(parents=True, exist_ok=True)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=target, text=True).strip()

    git("init", "-q")
    for attempt in range(3):
        try:
            git("fetch", "-q", "--depth=1", "--no-tags",
                f"https://github.com/PixelOS-AOSP/{repo}.git", rev)
            break
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    git("checkout", "-q", "--detach", rev)
    if git("rev-parse", "HEAD") != rev:
        raise RuntimeError(path)
    print(path, rev, flush=True)


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, lock["projects"].items()))
    manifest = root / "sources/manifest"
    projects = {p.get("path"): p.get("name") for p in
                ET.parse(manifest / "snippets/pixelos.xml").findall("project")}
    for path, (name, _) in lock["projects"].items():
        if path != "manifest" and projects.get(path) != "PixelOS-AOSP/" + name:
            raise ValueError(f"Not in PixelOS manifest: {path}")
