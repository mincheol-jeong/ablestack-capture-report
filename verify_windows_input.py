import json
import os
from pathlib import Path
from http.server import ThreadingHTTPServer
from queue import Queue
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4
from zipfile import ZipFile
from winpty import PtyProcess

from selftest import handler_for, scenario_config, verify_run, verify_word_report

password = uuid4().hex
local_data = Path(os.environ["RUNNER_TEMP"]) / "capture-cache-test"
local_data.mkdir()
cache = local_data / "ABLESTACK" / "CaptureReport"
with TemporaryDirectory() as directory, socket.socket() as unused:
    folder = Path(directory)
    unused.bind(("127.0.0.1", 0))
    port = str(unused.getsockname()[1])
    exe = folder / "CaptureReport.exe"
    shutil.copy2("CaptureReport.exe", exe)
    legacy = folder / "site.json"
    legacy.write_text("legacy configuration ignored", encoding="utf-8")
    env = {**os.environ, "ABLESTACK_CONSOLE_LANGUAGE": "en", "LOCALAPPDATA": str(local_data)}
    console = PtyProcess.spawn([str(exe)], cwd=str(folder), env=env, dimensions=(40, 200))
    queue = Queue()
    transcript = ""

    def read_output():
        try:
            while True:
                queue.put(console.read())
        except EOFError:
            queue.put(None)

    Thread(target=read_output, daemon=True).start()

    def respond(prompt, value, timeout=25):
        global transcript
        deadline = monotonic() + timeout
        cursor = len(transcript)
        if prompt in transcript:
            cursor = transcript.rfind(prompt)
        while prompt not in transcript[cursor:]:
            chunk = queue.get(timeout=max(0, deadline - monotonic()))
            assert chunk is not None, f"Exited before prompt {prompt!r}"
            transcript += chunk
        if "password (hidden)" in prompt:
            sleep(0.15)
        console.write(value + "\r")

    try:
        for prompt, value in [
            ("Deployment type (1 HCI / 2 VM / 3 Standalone) > ", "1"),
            ("ABLESTACK version (1 Europa / 2 Diplo) > ", "2"),
            ("Run in offline mode? (y/n) [y] > ", ""),
            ("Windows version (auto detect / 10 / 11) [auto] > ", ""),
            ("Capture browser (1 Chrome / 2 Edge / 3 Auto) [3] > ", ""),
            ("Project name [ABLESTACK] > ", "Windows wizard"),
            ("Operator > ", "Test operator"),
            ("Number of hosts > ", "0"),
            ("Allow untrusted HTTPS certificates from site equipment? (y/n) [y] > ", ""),
            ("Glue IP > ", "127.0.0.1"),
            ("Glue port [8443] > ", port),
            ("Glue username > ", "test-glue"),
            ("Glue password (hidden) > ", password),
            ("Mold protocol (http / https) [http] > ", "https"),
            ("Mold IP > ", "127.0.0.1"),
            ("Mold port [8080] > ", port),
            ("Mold username > ", "test-mold"),
            ("Mold password (hidden) > ", password),
            ("Wall port [8081] > ", port),
            ("Wall username > ", "test-wall"),
            ("Wall password (hidden) > ", password),
        ]:
            respond(prompt, value)
        respond("Press Enter to close this window.", "", timeout=150)
        assert console.wait() == 1, "Expected a report for unreachable mock targets."
    finally:
        console.close(force=True)

    assert password not in transcript
    assert legacy.read_text() == "legacy configuration ignored"
    assert {path.name for path in folder.iterdir()} == {"CaptureReport.exe", "output", "site.json"}
    metadata = next((folder / "output").glob("*/results.json"))
    text = metadata.read_text(encoding="utf-8")
    assert password not in text
    result = json.loads(text)
    assert result["project"] == "Windows wizard" and result["operator"] == "Test operator"
    assert {row["kind"] for row in result["targets"]} == {"glue", "mold", "wall"}
    assert all(row["endpoint"] == f"https://127.0.0.1:{port}" for row in result["targets"])
    with ZipFile(metadata.with_name("report.pptx")) as deck:
        assert deck.testzip() is None
        assert all(password.encode() not in deck.read(name) for name in deck.namelist())
    verify_word_report(metadata.parent, result, [password])
    print("Verified interactive Windows input, both report formats on connection failure, and password masking.")

with (TemporaryDirectory() as directory,
      ThreadingHTTPServer(("127.0.0.1", 0), handler_for(password, token := uuid4().hex)) as server):
    folder = Path(directory)
    config, expected = scenario_config(
        "hci-dashboards", f"http://127.0.0.1:{server.server_port}", password, token, "",
    )
    (folder / "test-settings.json").write_text(json.dumps(config), encoding="utf-8")
    runtime, = cache.glob("runtime-*")
    app, = cache.glob("app-*")
    browsers, = cache.glob("browsers-*")
    with (runtime / "python314._pth").open("ab") as file:
        file.write(b"# changed for the cache test\n")
    (app / "windows_capture.py").write_text("raise SystemExit(77)\n", encoding="utf-8")
    (browsers / "unexpected.txt").touch()
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        process = subprocess.run(
            [str(Path("CaptureReport.exe").resolve()), "--network", "offline", "--browser", "auto",
             "--config", "test-settings.json", "--out", "output"],
            cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=120,
        )
        assert process.returncode == 0, (process.stdout, process.stderr)
        assert "ablestack-capture-report v1.4.11" in process.stdout
        result_file, = (folder / "output").glob("*/results.json")
        verify_run(result_file.parent, expected, [password, token], False)
        runtime, = cache.glob("runtime-*-repair-*")
        app, = cache.glob("app-*-repair-*")
        browsers, = cache.glob("browsers-*-repair-*")
        assert (app / "windows_capture.py").read_bytes() == Path("windows_capture.py").read_bytes()
        assert (app / "VERSION").read_text().strip() == "1.4.11"
        assert not (browsers / "unexpected.txt").exists()
        launch_test = """
import sys
sys.path[:0] = sys.argv[2:4]
from selftest import verify_terminal_capture
import windows_capture

def launch_bundled(chromium, timeout, choice):
    browser = chromium.launch(executable_path=sys.argv[1], chromium_sandbox=True, timeout=timeout * 1000)
    assert browser.version == "159.0.8154.59", browser.version
    return browser

windows_capture.launch_browser = launch_bundled
verify_terminal_capture(sys.argv[4], True)
"""
        subprocess.run([str(runtime / "python.exe"), "-B", "-c", launch_test,
                        str(browsers / "chromium" / "chrome-headless-shell-win64" / "chrome-headless-shell.exe"),
                        str(app), str(Path.cwd()), f"http://127.0.0.1:{server.server_port}"],
                       env=env, timeout=90, check=True)
        print("Verified application, Python, and browser cache repair and patched Chromium launch.")
        print("Verified the Windows EXE generates both reports with byte-identical captured PNGs in offline mode.")
    finally:
        server.shutdown()
        worker.join()
