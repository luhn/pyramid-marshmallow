import argparse
import os.path

import pytest

from pyramid_marshmallow.openapi.cli.base import (
    base_parser,
    import_app,
    import_attr,
)
from tests.pkgs import cliapp

INI = """\
[app:main]
use = call:tests.pkgs.cliapp:main
openapi.title = Gadgets
"""


class TestImportAttr:
    def test_attribute(self):
        assert import_attr("os.path:join") is os.path.join

    def test_call(self):
        app = import_attr("tests.pkgs.cliapp:make_app()")
        assert app is not cliapp.app
        assert app.registry.settings["openapi.title"] == "Widgets"

    def test_missing_module(self):
        with pytest.raises(ImportError):
            import_attr("tests.pkgs.missing:app")

    def test_missing_attribute(self):
        with pytest.raises(AttributeError):
            import_attr("tests.pkgs.cliapp:missing")


class TestImportApp:
    def call(self, app=None, ini=None):
        return import_app(argparse.Namespace(app=app, ini=ini))

    def test_app(self):
        assert self.call(app="tests.pkgs.cliapp:app") is cliapp.app

    def test_ini(self, tmp_path):
        ini = tmp_path / "app.ini"
        ini.write_text(INI)
        app = self.call(ini=str(ini))
        assert app.registry.settings["openapi.title"] == "Gadgets"

    def test_both(self):
        with pytest.raises(ValueError):
            self.call(app="tests.pkgs.cliapp:app", ini="app.ini")

    def test_neither(self):
        with pytest.raises(ValueError):
            self.call()


class TestBaseParser:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.parser = base_parser()

    def test_defaults(self):
        args = self.parser.parse_args([])
        assert args.app is None
        assert args.ini is None
        assert args.watch is False
        assert args.zone is None
        assert args.merge is None

    def test_all_args(self):
        args = self.parser.parse_args(
            [
                "tests.pkgs.cliapp:app",
                "--ini",
                "app.ini",
                "--watch",
                "--zone",
                "public",
                "--merge",
                "a.yaml",
                "b.yaml",
            ]
        )
        assert args.app == "tests.pkgs.cliapp:app"
        assert args.ini == "app.ini"
        assert args.watch is True
        assert args.zone == "public"
        assert args.merge == ["a.yaml", "b.yaml"]
