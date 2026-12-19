"""Fetch pinned distribution files at build time. The installed app stays offline."""

import hashlib
import io
from urllib.request import urlopen
from zipfile import ZipFile

from buddy.firmware import BUNDLE, FACTORY, FIRMWARE, HASHES, LICENSE, TOOL, check_bundle, digest

ESP_URL = (
    "https://github.com/espressif/esptool/releases/download/v5.7.0/"
    "esptool-v5.7.0-windows-amd64.zip"
)
ESP_HASH = "c97911246149141eab535b3a6dd5367cd3c16ba17098bce27ac6af780708c9e9"
IMAGE_URL = f"https://github.com/icepuente/codex-buddy/releases/download/{FIRMWARE}/{FACTORY}"


def download(url, expected):
    with urlopen(url, timeout=90) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Unexpected SHA-256 for {url}")
    return data


def prepare():
    BUNDLE.mkdir(parents=True, exist_ok=True)

    def needed(name):
        path = BUNDLE / name
        return not path.is_file() or digest(path) != HASHES[name]

    if needed(FACTORY):
        (BUNDLE / FACTORY).write_bytes(download(IMAGE_URL, HASHES[FACTORY]))
    if needed(TOOL) or needed(LICENSE):
        with ZipFile(io.BytesIO(download(ESP_URL, ESP_HASH))) as z:
            for dest, source in [(TOOL, TOOL), (LICENSE, "LICENSE")]:
                data = z.read("esptool-windows-amd64/" + source)
                if dest == LICENSE:
                    data = data.replace(b"\r\n", b"\n")
                (BUNDLE / dest).write_bytes(data)
    check_bundle()
    print(f"Verified the bundled {FIRMWARE} factory image and esptool.")


if __name__ == "__main__":
    prepare()
