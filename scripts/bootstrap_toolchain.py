"""Install portable official toolchain under workspace, without administrator changes."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from zipfile import ZipFile
import hashlib
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2] / "toolchain"
CACHE = ROOT / "downloads"
CACHE.mkdir(parents=True, exist_ok=True)


def get(url):
    return urlopen(url, timeout=60).read()


def download(name, url, expected, algorithm="sha256"):
    path = CACHE / name
    if not path.exists() or hashlib.new(algorithm, path.read_bytes()).hexdigest() != expected:
        partial = path.with_suffix(".part")
        print("Downloading " + name, flush=True)
        with urlopen(url, timeout=60) as response, partial.open("wb") as target:
            while block := response.read(1024 * 1024):
                target.write(block)
        if hashlib.new(algorithm, partial.read_bytes()).hexdigest() != expected:
            raise RuntimeError("checksum mismatch: " + name)
        partial.replace(path)
    print("Verified " + name, flush=True)
    return path


def install_sdk():
    base = "https://dl.google.com/android/repository/"
    tree = ET.fromstring(get(base + "repository2-3.xml"))
    package = next(p for p in tree if p.get("path") == "cmdline-tools;latest")
    archive = next(a for a in package.findall("./archives/archive") if a.findtext("host-os") == "windows")
    name = archive.findtext("complete/url")
    checksum = archive.findtext("complete/checksum")
    zipped = download(name, base + name, checksum, "sha1")
    dest = ROOT / "android-sdk" / "cmdline-tools" / "latest"
    dest.mkdir(parents=True, exist_ok=True)
    with ZipFile(zipped) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            relative = Path(info.filename).relative_to("cmdline-tools")
            if ".." in relative.parts:
                raise ValueError("invalid archive path")
            target = dest / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
    return {"sdk": str(ROOT / "android-sdk"), "sdk_url": base + name, "sdk_sha1": checksum}


def install_jdk():
    name = "microsoft-jdk-21.0.13.0.2-windows-x64.zip"
    url = "https://aka.ms/download-jdk/" + name
    checksum = get(url + ".sha256sum.txt").decode().split()[0]
    if len(checksum) != 64:
        raise ValueError("invalid JDK checksum")
    zipped = download(name, url, checksum)
    dest = ROOT / "java"
    dest.mkdir(exist_ok=True)
    with ZipFile(zipped) as z:
        z.extractall(dest)
        home = dest / z.namelist()[0].split("/")[0]
    return {"java": str(home), "java_url": url, "java_sha256": checksum}


def install_node():
    versions = json.loads(get("https://nodejs.org/dist/index.json"))
    version = next(v["version"] for v in versions if v["version"].startswith("v22.") and v["lts"])
    name = "node-" + version + "-win-x64.zip"
    base = "https://nodejs.org/dist/" + version + "/"
    sums = get(base + "SHASUMS256.txt").decode()
    checksum = next(line.split()[0] for line in sums.splitlines() if line.split()[-1] == name)
    zipped = download(name, base + name, checksum)
    dest = ROOT / "node"
    dest.mkdir(exist_ok=True)
    with ZipFile(zipped) as z:
        z.extractall(dest)
    return {"node": str(dest / name.removesuffix(".zip")), "node_url": base + name, "node_sha256": checksum}


if __name__ == "__main__":
    manifest = {}
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(lambda f: f(), [install_sdk, install_jdk, install_node]):
            manifest.update(result)
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2), flush=True)

