import pytest
import yaml
from bs4 import BeautifulSoup
from webtest import TestApp

from pyramid_marshmallow.openapi.cli.serve import create_wsgi_app, parser
from tests.pkgs import cliapp


class TestCreateWsgiApp:
    def app(self, *argv):
        args = parser.parse_args(argv)
        return TestApp(create_wsgi_app(args, cliapp.app.registry))

    def test_defaults(self):
        args = parser.parse_args([])
        assert args.host == "0.0.0.0"
        assert args.port == 8080

    def test_port(self):
        assert parser.parse_args(["--port", "9000"]).port == 9000

    def test_index(self):
        response = self.app().get("/")
        assert response.content_type == "text/html"
        soup = BeautifulSoup(response.text, "html.parser")
        assert soup.title.string == "Widgets 1.0.0"

    def test_json(self):
        spec = self.app().get("/spec.json").json
        assert spec["info"] == {"title": "Widgets", "version": "1.0.0"}
        assert list(spec["paths"]) == ["/widgets", "/widgets/{id}"]

    def test_yaml(self):
        app = self.app()
        spec = app.get("/spec.json").json
        response = app.get("/spec.yaml")
        assert response.content_type == "text/yaml"
        assert yaml.safe_load(response.text) == spec

    @pytest.mark.parametrize("url", ["/spec.json", "/spec.yaml"])
    def test_zone(self, url):
        spec = yaml.safe_load(self.app("--zone", "public").get(url).text)
        assert list(spec["paths"]) == ["/widgets"]

    def test_merge(self):
        app = self.app("--merge", "tests.pkgs.mergespec:merge.yaml")
        spec = app.get("/spec.json").json
        assert spec["info"]["description"] == "My API"
