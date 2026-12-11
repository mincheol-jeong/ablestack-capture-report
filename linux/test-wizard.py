"""Exercise the installed Rocky Linux launcher through a real terminal."""

from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
from select import select
import socket
import subprocess
from tempfile import TemporaryDirectory
import termios
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

from selftest import handler_for, scenario_config, verify_run


def verify_no_setup_files(folder, expected):
    assert {path.name for path in folder.iterdir()} == expected


def run_wizard(folder, responses, expected_code):
    master, slave = pty.openpty()
    process = subprocess.Popen(
        ["ablestack-capture-report"], cwd=folder, stdin=slave, stdout=slave, stderr=slave,
        env={**os.environ, "ABLESTACK_CONSOLE_LANGUAGE": "en"},
    )
    transcript = bytearray()
    cursor = 0
    try:
        for prompt, response in responses:
            marker = (prompt + " > ").encode()
            deadline = monotonic() + 8
            while (position := transcript.find(marker, cursor)) < 0:
                remaining = deadline - monotonic()
                if process.poll() is not None or remaining <= 0 or not select([master], [], [], remaining)[0]:
                    raise AssertionError(f"Missing prompt: {prompt}")
                transcript.extend(os.read(master, 4096))
            cursor = position + len(marker)
            if "password (hidden)" in prompt:
                while termios.tcgetattr(slave)[3] & termios.ECHO:
                    if monotonic() >= deadline:
                        raise AssertionError("Password input left terminal echo enabled")
                    sleep(0.01)
            os.write(master, b"\x04" if response is None else (response + "\n").encode())
        deadline = monotonic() + 90
        while process.poll() is None or select([master], [], [], 0)[0]:
            if monotonic() >= deadline:
                raise AssertionError("Launcher did not finish in time")
            if select([master], [], [], 0.1)[0]:
                transcript.extend(os.read(master, 4096))
        if process.wait(timeout=5) != expected_code:
            raise AssertionError(f"Unexpected launcher exit code: {process.returncode}")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        os.close(master)
        os.close(slave)
    return transcript.decode()


def run_test():
    password = uuid4().hex
    token = uuid4().hex
    with (TemporaryDirectory(dir=Path.home()) as directory, socket.socket() as unused,
          ThreadingHTTPServer(("127.0.0.1", 0), handler_for(password, token)) as server):
        folder = Path(directory)
        config_path = folder / "site.json"
        deployment = "Deployment type (1 HCI / 2 VM / 3 Standalone)"
        run_wizard(folder, [(deployment, None)], 2)
        verify_no_setup_files(folder, set())

        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
        config, expected = scenario_config("hci-dashboards", f"http://127.0.0.1:{server.server_port}",
                                           password, token, f"http://127.0.0.1:{port}/")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            result = subprocess.run(
                ["ablestack-capture-report", "-"], cwd=folder, input=json.dumps(config),
                capture_output=True, text=True, check=True, timeout=90,
            )
            logs = result.stdout + result.stderr
            assert password not in logs and token not in logs
            verify_no_setup_files(folder, {"output"})
            report = next((folder / "output").glob("*/report.pptx"))
            verify_run(report.parent, expected, [password, token], False)
            assert report.stat().st_uid == os.geteuid()
        finally:
            server.shutdown()
            worker.join()

        # A file left by an older version must not take over the interactive setup.
        original = b"legacy configuration ignored"
        config_path.write_bytes(original)
        europa = os.geteuid() == 0
        cube, glue, mold, wall = (19090, 18443, 18443, 18081) if europa else (9090, 8443, 8080, 8081)
        responses = [
            (deployment, "1"), ("ABLESTACK version (1 Europa / 2 Diplo)", "1" if europa else "2"),
            ("Project name [ABLESTACK]", "Rocky HCI"),
            ("Operator", "Operator"), ("Number of hosts", "2"),
            ("Allow untrusted HTTPS certificates from site equipment? (y/n) [y]", ""),
            ("Use the same account for all Cube hosts? (y/n) [y]", "n"),
        ]
        for index in (1, 2):
            name = f"ablecube{index}"
            responses.extend([
                (f"Cube {index} name [{name}]", ""), (f"{name} IP", "127.0.0.1"),
                (f"{name} port [{cube}]", "" if index == 1 else str(port)), (f"{name} username", name),
                (f"{name} password (hidden)", password),
            ])
        responses.extend([
            ("Master host number [1]", "2"),
            ("Glue IP", "127.0.0.1"), (f"Glue port [{glue}]", ""),
            ("Glue username", "glue"), ("Glue password (hidden)", password),
        ])
        if not europa:
            responses.append(("Mold protocol (http / https) [http]", ""))
        responses.extend([
            ("Mold IP", "127.0.0.1"), (f"Mold port [{mold}]", ""),
            ("Mold username", "mold"), ("Mold password (hidden)", password),
            (f"Wall port [{wall}]", ""), ("Wall username", "wall"), ("Wall password (hidden)", password),
        ])
        logs = run_wizard(folder, responses, 1)
        assert password not in logs
        verify_no_setup_files(folder, {"site.json", "output"})
        assert config_path.read_bytes() == original
        results = [path.read_text() for path in (folder / "output").glob("*/results.json")]
        assert all(password not in text and token not in text for text in results)
        saved = next(result for text in results if (result := json.loads(text))["project"] == "Rocky HCI")
        assert saved["deployment_type"] == "HCI" and saved["operator"] == "Operator"
        mold_scheme = "https" if europa else "http"
        expected_endpoints = {
            f"https://127.0.0.1:{port}", f"https://127.0.0.1:{cube}", f"https://127.0.0.1:{glue}",
            f"{mold_scheme}://127.0.0.1:{mold}", f"https://127.0.0.1:{wall}",
        }
        assert {target["endpoint"] for target in saved["targets"]} == expected_endpoints
        ccvm = next(row for row in saved["targets"] if row.get("screen") == "CCVM 터미널")
        assert ccvm["name"].startswith("ablecube2")
        assert len(list((folder / "output").glob("*/report.pptx"))) == 2
        assert len(list((folder / "output").glob("*/report.docx"))) == 2
        print(f"Rocky Linux wizard verified for UID {os.geteuid()}: "
              "input without a configuration file, password masking, and PPTX generation")


if __name__ == "__main__":
    run_test()
