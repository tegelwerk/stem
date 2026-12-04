from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def tiled_server(tmp_path_factory: pytest.TempPathFactory):
    """A temporary writable Tiled server, or the one in GLOSSY_TEST_TILED_URI."""
    uri = os.environ.get("GLOSSY_TEST_TILED_URI")
    if uri:
        yield uri, os.environ.get("GLOSSY_TEST_TILED_API_KEY")
        return
    tiled = shutil.which("tiled") or str(Path(sys.executable).parent / "tiled")
    if not Path(tiled).exists():
        pytest.skip("tiled server not installed")
    port = _free_port()
    key = "testsecret"
    workdir = tmp_path_factory.mktemp("tiled")
    log = open(workdir / "tiled.log", "w")  # noqa: SIM115
    proc = subprocess.Popen(
        [tiled, "serve", "catalog", "--temp", "--api-key", key, "--port", str(port)],
        cwd=workdir,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    uri = f"http://127.0.0.1:{port}"
    deadline = time.time() + 60
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            if httpx.get(f"{uri}/api/v1/", timeout=1).status_code < 500:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    if proc.poll() is not None or time.time() >= deadline:
        proc.kill()
        pytest.fail("tiled server did not start: " + (workdir / "tiled.log").read_text()[-2000:])
    yield uri, key
    proc.terminate()
    proc.wait(timeout=10)


AUTH = {"Authorization": "Bearer dev"}
