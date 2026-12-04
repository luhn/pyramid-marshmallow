import json

import pytest
import yaml
from bs4 import BeautifulSoup

from pyramid_marshmallow.openapi.cli.generate import generate, parser

APP = "tests.pkgs.cliapp:app"
INI = """\
[app:main]
use = call:tests.pkgs.cliapp:main
openapi.title = Gadgets
"""


class TestGenerate:
    @pytest.fixture(autouse=True)
    def _setup(self, capsys):
        self.capsys = capsys

    def call(self, *argv):
        generate(parser.parse_args(argv))
        return self.capsys.readouterr().out

    def test_defaults(self):
        args = parser.parse_args([APP])
        assert args.format == "json"
        assert args.output == "-"

    def test_json(self):
        out = self.call(APP)
        spec = json.loads(out)
        assert out == json.dumps(spec, sort_keys=True) + "\n"
        assert spec["info"] == {"title": "Widgets", "version": "1.0.0"}
        assert list(spec["paths"]) == ["/widgets", "/widgets/{id}"]

    def test_yaml(self):
        spec = json.loads(self.call(APP))
        assert yaml.safe_load(self.call(APP, "--format", "yaml")) == spec

    def test_html(self):
        out = self.call(APP, "--format", "html")
        soup = BeautifulSoup(out, "html.parser")
        assert soup.title.string == "Widgets 1.0.0"

    def test_invalid_format(self):
        with pytest.raises(ValueError):
            self.call(APP, "--format", "xml")

    def test_output(self, tmp_path):
        spec = json.loads(self.call(APP))
        output = tmp_path / "spec.json"
        assert self.call(APP, "--output", str(output)) == "Spec generated\n"
        assert json.loads(output.read_text()) == spec

    def test_zone(self):
        spec = json.loads(self.call(APP, "--zone", "public"))
        assert list(spec["paths"]) == ["/widgets"]

    def test_merge(self):
        spec = json.loads(
            self.call(APP, "--merge", "tests.pkgs.mergespec:merge.yaml")
        )
        assert spec["info"]["description"] == "My API"

    def test_ini(self, tmp_path):
        ini = tmp_path / "app.ini"
        ini.write_text(INI)
        spec = json.loads(self.call("--ini", str(ini)))
        assert spec["info"]["title"] == "Gadgets"
