import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup

# These run the installed commands in subprocesses, so they are slow.
pytestmark = pytest.mark.slow

APP = "tests.pkgs.cliapp:app"
ROOT = Path(__file__).resolve().parents[3]
ENV = {**os.environ, "PYTHONPATH": str(ROOT)}
INI = """\
[app:main]
use = call:tests.pkgs.cliapp:main
openapi.title = Gadgets
"""


def script(name):
    return str(Path(sys.executable).parent / name)


def write_merge(path, description):
    path.write_text(yaml.safe_dump({"info": {"description": description}}))
    # Push the mtime forward so the polling monitor always sees a change.
    mtime = time.time() + 2
    os.utime(path, (mtime, mtime))


def wait_for(fn, timeout=20, message="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = fn()
        except (OSError, ValueError):
            result = None
        if result:
            return result
        time.sleep(0.1)
    pytest.fail(f"Timed out waiting for {message}")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def start(tmp_path):
    """
    Start a command in the background and terminate it when the test ends.
    Its output is captured by pytest along with the test's.

    """
    procs = []

    def start(name, *args, env=None):
        proc = subprocess.Popen(
            [script(name), *args],
            env={**ENV, **(env or {})},
            cwd=tmp_path,
        )
        procs.append(proc)
        return proc

    yield start

    for proc in procs:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


class Watcher:
    """
    Start commands with ``--watch`` and wait for hupper to watch a file.

    hupper gives no signal when it starts watching a file, and misses any
    change made before then.  The commands are run with
    :class:`tests.openapi.cli.helpers.ReadyMonitor`, which writes each path
    to a file once it is being watched.

    """

    def __init__(self, tmp_path, start):
        self.ready = tmp_path / "hupper-ready.txt"
        self._start = start

    def start(self, name, *args):
        env = {
            "HUPPER_DEFAULT_MONITOR": "tests.openapi.cli.helpers.ReadyMonitor",
            "HUPPER_READY_FILE": str(self.ready),
        }
        return self._start(name, *args, "--watch", env=env)

    def wait_until_watching(self, path):
        wait_for(
            lambda: str(path) in self.ready.read_text().splitlines(),
            message=f"hupper to watch {path}",
        )


@pytest.fixture
def watcher(tmp_path, start):
    return Watcher(tmp_path, start)


class TestGenerateSpec:
    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path):
        self.tmp_path = tmp_path

    def run(self, *args, check=True):
        result = subprocess.run(
            [script("generate-spec"), *args],
            env=ENV,
            cwd=self.tmp_path,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if check:
            assert result.returncode == 0, result.stderr
        return result

    def spec(self, *args):
        return json.loads(self.run(*args).stdout)

    def test_stdout(self):
        spec = self.spec(APP)
        assert spec["info"] == {"title": "Widgets", "version": "1.0.0"}
        assert list(spec["paths"]) == ["/widgets", "/widgets/{id}"]

    def test_yaml(self):
        out = self.run(APP, "--format", "yaml").stdout
        assert yaml.safe_load(out) == self.spec(APP)

    def test_html(self):
        out = self.run(APP, "--format", "html").stdout
        soup = BeautifulSoup(out, "html.parser")
        assert soup.title.string == "Widgets 1.0.0"

    def test_output(self):
        output = self.tmp_path / "spec.json"
        result = self.run(APP, "--output", str(output))
        assert result.stdout == "Spec generated\n"
        assert json.loads(output.read_text()) == self.spec(APP)

    def test_zone(self):
        spec = self.spec(APP, "--zone", "public")
        assert list(spec["paths"]) == ["/widgets"]

    def test_merge(self):
        merge = self.tmp_path / "merge.yaml"
        write_merge(merge, "My API")
        spec = self.spec(APP, "--merge", str(merge))
        assert spec["info"]["description"] == "My API"

    def test_ini(self):
        ini = self.tmp_path / "app.ini"
        ini.write_text(INI)
        spec = self.spec("--ini", str(ini))
        assert spec["info"]["title"] == "Gadgets"

    def test_no_app(self):
        result = self.run(check=False)
        assert result.returncode != 0
        assert "Must specify one of" in result.stderr

    def test_watch_stdout(self):
        result = self.run(APP, "--watch", check=False)
        assert result.returncode == 1
        assert "Cannot use stdout output with `--watch`" in result.stderr

    def test_watch(self, watcher):
        merge = self.tmp_path / "merge.yaml"
        output = self.tmp_path / "spec.json"
        write_merge(merge, "One")
        watcher.start(
            "generate-spec",
            APP,
            "--output",
            str(output),
            "--merge",
            str(merge),
        )

        def description():
            return json.loads(output.read_text())["info"]["description"]

        wait_for(lambda: description() == "One", message="first spec")
        watcher.wait_until_watching(merge)
        write_merge(merge, "Two")
        wait_for(lambda: description() == "Two", message="regenerated spec")

    def test_watch_no_merge(self, watcher):
        output = self.tmp_path / "spec.json"
        watcher.start("generate-spec", APP, "--output", str(output))
        spec = wait_for(lambda: json.loads(output.read_text()), message="spec")
        assert spec["info"]["title"] == "Widgets"


class TestServeSpec:
    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path, start):
        self.tmp_path = tmp_path
        self.start = start

    def serve(self, *args, start=None):
        port = free_port()
        (start or self.start)(
            "serve-spec",
            APP,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            *args,
        )
        url = f"http://127.0.0.1:{port}"
        wait_for(lambda: self.get(url + "/spec.json"), message="server")
        return url

    def get(self, url):
        with urllib.request.urlopen(url, timeout=5) as response:
            content_type = response.headers.get_content_type()
            return content_type, response.read().decode()

    def spec(self, url):
        return json.loads(self.get(url + "/spec.json")[1])

    def test_index(self):
        content_type, body = self.get(self.serve() + "/")
        assert content_type == "text/html"
        soup = BeautifulSoup(body, "html.parser")
        assert soup.title.string == "Widgets 1.0.0"

    def test_json(self):
        spec = self.spec(self.serve())
        assert spec["info"] == {"title": "Widgets", "version": "1.0.0"}
        assert list(spec["paths"]) == ["/widgets", "/widgets/{id}"]

    def test_yaml(self):
        url = self.serve()
        content_type, body = self.get(url + "/spec.yaml")
        assert content_type == "text/yaml"
        assert yaml.safe_load(body) == self.spec(url)

    def test_zone(self):
        spec = self.spec(self.serve("--zone", "public"))
        assert list(spec["paths"]) == ["/widgets"]

    def test_merge(self):
        merge = self.tmp_path / "merge.yaml"
        write_merge(merge, "My API")
        spec = self.spec(self.serve("--merge", str(merge)))
        assert spec["info"]["description"] == "My API"

    def test_watch(self, watcher):
        merge = self.tmp_path / "merge.yaml"
        write_merge(merge, "One")
        url = self.serve("--merge", str(merge), start=watcher.start)
        assert self.spec(url)["info"]["description"] == "One"
        watcher.wait_until_watching(merge)
        write_merge(merge, "Two")
        wait_for(
            lambda: self.spec(url)["info"]["description"] == "Two",
            message="reloaded server",
        )

    def test_watch_no_merge(self, watcher):
        url = self.serve(start=watcher.start)
        assert self.spec(url)["info"]["title"] == "Widgets"
