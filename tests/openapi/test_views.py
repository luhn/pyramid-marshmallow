import json
from unittest.mock import Mock

import pytest
import yaml
from bs4 import BeautifulSoup
from pyramid import testing

from pyramid_marshmallow.openapi.spec import ISpecGenerator
from pyramid_marshmallow.openapi.views import html_view, json_view, yaml_view

SPEC = {
    "openapi": "3.0.2",
    "info": {"title": "Widget API", "version": "1.0.0"},
    "paths": {"/widgets": {"get": {"summary": "List widgets."}}},
}


class _ViewTest:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.config = testing.setUp()
        self.generator = Mock(return_value=SPEC)
        self.config.registry.registerUtility(self.generator, ISpecGenerator)
        self.request = testing.DummyRequest()
        yield
        testing.tearDown()

    def call(self, **kwargs):
        return self.view(self.request, **kwargs)

    def test_defaults(self):
        self.call()
        self.generator.assert_called_once_with(None, None)

    def test_zone_and_merge(self):
        self.call(zone="public", merge=["a.yaml"])
        self.generator.assert_called_once_with("public", ["a.yaml"])


class TestJsonView(_ViewTest):
    view = staticmethod(json_view)

    def test_response(self):
        response = self.call()
        assert response.headers["Content-Type"] == "application/json"
        assert json.loads(response.text) == SPEC

    def test_compact(self):
        assert self.call().text == json.dumps(SPEC)

    def test_pretty(self):
        self.request.GET["pretty"] = ""
        assert self.call().text == json.dumps(SPEC, indent=2)


class TestHtmlView(_ViewTest):
    view = staticmethod(html_view)

    def test_response(self):
        response = self.call()
        assert response.content_type == "text/html"
        soup = BeautifulSoup(response.text, "html.parser")
        assert soup.title.string == "Widget API 1.0.0"
        el = soup.find("script", id="spec")
        assert json.loads(el.string) == SPEC


class TestYamlView(_ViewTest):
    view = staticmethod(yaml_view)

    def test_response(self):
        response = self.call()
        assert response.content_type == "text/yaml"
        assert yaml.safe_load(response.text) == SPEC
