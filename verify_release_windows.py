from hashlib import sha256
import json
import mmap
from pathlib import Path
import sys
from urllib.parse import urlsplit
from zipfile import ZipFile

exe = Path(sys.argv[1])
manifest = json.loads(Path("windows-packages.json").read_bytes())
packages = {Path(urlsplit(item["url"]).path).name: item for key in ('runtime', 'browser') for item in manifest[key]}
with ZipFile(exe) as archive:
    assert set(archive.namelist()) == packages.keys()
    for name, attrs in packages.items():
        assert archive.getinfo(name).file_size == attrs["size"], name
        digest = sha256()
        with archive.open(name) as payload:
            for chunk in iter(lambda: payload.read(1024 * 1024), b""):
                digest.update(chunk)
        assert digest.hexdigest() == attrs["sha256"], name
        print(f"Verified offline Windows dependency: {name}")
with exe.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
    assert data[:2] == b"MZ"
    for name in ("layout.docx", "layout.pptx", "word_report.py", "report.py", "capture_report.py", "config.py", "windows_capture.py", "browser.py", "console_text.py"):
        source = Path(name).read_bytes()
        assert data.find(source) != -1 or data.find(source.replace(b"\n", b"\r\n")) != -1, name
        print(f"Verified embedded report source: {name}")
