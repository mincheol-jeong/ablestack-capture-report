"""Download and verify the archives for the self-contained Windows executable."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from shutil import copy2
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import urlopen
from zipfile import ZIP_STORED, ZipFile, is_zipfile

MARKER = "INSTALLATION_COMPLETE"
PYTHON_PATH = b"python314.zip\n.\nLib\\site-packages\n"


def sha256_stream(source):
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def verified(file, package):
    if not file.is_file() or file.stat().st_size != package["size"]:
        return False
    with file.open("rb") as source:
        return sha256_stream(source) == package["sha256"]


def cache_hash(group, packages, cache):
    records = {MARKER: hashlib.sha256(b"").hexdigest()}
    for package in packages:
        directory = PurePosixPath(package["directory"])
        if group == "browser":
            records[(directory / MARKER).as_posix()] = records[MARKER]
        with ZipFile(cache / Path(urlsplit(package["url"]).path).name) as archive:
            for entry in archive.infolist():
                if not entry.is_dir():
                    name = (directory / entry.filename).as_posix()
                    if name in records:
                        raise ValueError(f"캐시에 같은 이름의 파일이 있습니다. {name}")
                    with archive.open(entry) as source:
                        records[name] = sha256_stream(source)
    if group == "runtime":
        records["python314._pth"] = hashlib.sha256(PYTHON_PATH).hexdigest()
    text = "".join(sorted(f"{digest}  {name}\n" for name, digest in records.items()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bundle_executable(launcher, output, packages):
    if is_zipfile(launcher):
        raise ValueError("패키지 추가 전의 실행 파일을 지정합니다.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        bundled = Path(temporary) / output.name
        copy2(launcher, bundled)
        # The PE image contains the launcher. A normal ZIP at the end holds the packages.
        with ZipFile(bundled, "a", compression=ZIP_STORED) as archive:
            for package in packages:
                archive.write(package, arcname=package.name)
        bundled.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, help="Go로 빌드한 Windows 실행 파일")
    parser.add_argument("--output", type=Path, help="폐쇄망 패키지가 포함된 실행 파일")
    parser.add_argument("--update-cache-hashes", action="store_true", help="검증한 패키지의 캐시 체크섬을 갱신합니다.")
    options = parser.parse_args()
    if (options.launcher is None) != (options.output is None):
        parser.error("--launcher와 --output을 함께 지정합니다.")
    root = Path(__file__).resolve().parent
    manifest_path = root / "windows-packages.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cache = root / "dist" / ".offline-packages"
    cache.mkdir(parents=True, exist_ok=True)
    archives = []
    for package in manifest["runtime"] + manifest["browser"]:
        filename = Path(urlsplit(package["url"]).path).name
        destination = cache / filename
        archives.append(destination)
        if verified(destination, package):
            continue
        print(f"{package['name']} 다운로드 중", flush=True)
        with TemporaryDirectory(dir=cache) as temporary:
            download = Path(temporary) / filename
            with urlopen(package["url"], timeout=60) as response, download.open("wb") as output:
                if urlsplit(response.url).scheme != "https":
                    raise ValueError(f"HTTPS 다운로드 주소가 필요합니다: {filename}")
                remaining = package["size"] + 1
                while remaining:
                    chunk = response.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    output.write(chunk)
                    remaining -= len(chunk)
            if not verified(download, package):
                raise ValueError(f"크기 또는 SHA-256이 일치하지 않습니다: {filename}")
            download.replace(destination)
    for group in ("runtime", "browser"):
        key = f"{group}_cache_sha256"
        digest = cache_hash(group, manifest[group], cache)
        if options.update_cache_hashes:
            manifest[key] = digest
        elif manifest.get(key) != digest:
            raise ValueError(f"Windows 캐시 체크섬이 일치하지 않습니다. {group}")
    if options.update_cache_hashes:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("EXE 내장용 Windows 패키지 확인 완료")
    if options.launcher is not None:
        bundle_executable(options.launcher, options.output, archives)


if __name__ == "__main__":
    main()
