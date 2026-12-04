import json
from unittest.mock import Mock

import pytest
import yaml
from bs4 import BeautifulSoup
from pyramid import testing
from pyramid.util import takes_one_arg

from pyramid_marshmallow.openapi.spec import ISpecGenerator
from pyramid_marshmallow.openapi.views import (
    _inject_params,
    add_openapi_html_view,
    add_openapi_json_view,
    add_openapi_yaml_view,
    html_view,
    json_view,
    yaml_view,
)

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


class TestInjectParams:
    def test_call(self):
        def view(request, zone=None, merge=None):
            return request, zone, merge

        wrapper = _inject_params(view, zone="public", merge=["a.yaml"])
        assert wrapper("request") == ("request", "public", ["a.yaml"])

    def test_defaults(self):
        def view(request, zone=None, merge=None):
            return request, zone, merge

        wrapper = _inject_params(view)
        assert wrapper("request") == ("request", None, None)

    def test_wraps(self):
        def view(request, zone=None, merge=None):
            """Docstring."""

        wrapper = _inject_params(view)
        assert wrapper.__name__ == "view"
        assert wrapper.__doc__ == "Docstring."
        assert wrapper.__module__ == __name__
        assert wrapper.__wrapped__ is view

    def test_request_only(self):
        # Pyramid must call the wrapper with only the request.  On PyPy it
        # can't tell that a `functools.partial` takes only the request.
        def view(request, zone=None, merge=None):
            pass

        wrapper = _inject_params(view, zone="public")
        assert takes_one_arg(wrapper, argname="request")


@pytest.mark.parametrize(
    "directive, view",
    [
        (add_openapi_json_view, json_view),
        (add_openapi_html_view, html_view),
        (add_openapi_yaml_view, yaml_view),
    ],
)
class TestDirectives:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.mock_config = Mock()
        self.request = testing.DummyRequest()
        config = testing.setUp(request=self.request)
        self.generator = Mock(return_value=SPEC)
        config.registry.registerUtility(self.generator, ISpecGenerator)
        yield
        testing.tearDown()

    def call_wrapper(self):
        """
        Call the view passed to `add_view` and return the arguments it passed
        to the spec generator.

        """
        [wrapper], _ = self.mock_config.add_view.call_args
        wrapper(self.request)
        return self.generator.call_args.args

    def test_add_view(self, directive, view):
        directive(
            self.mock_config,
            zone="public",
            merge=["a.yaml"],
            route_name="spec",
        )
        [wrapper], kwargs = self.mock_config.add_view.call_args
        assert wrapper.__wrapped__ is view
        assert kwargs == {"route_name": "spec", "api_zone": False}
        assert self.call_wrapper() == ("public", ["a.yaml"])

    def test_defaults(self, directive, view):
        directive(self.mock_config)
        [wrapper], kwargs = self.mock_config.add_view.call_args
        assert wrapper.__wrapped__ is view
        assert kwargs == {"api_zone": False}
        assert self.call_wrapper() == (None, None)

    def test_api_zone_override(self, directive, view):
        directive(self.mock_config, api_zone="docs")
        _, kwargs = self.mock_config.add_view.call_args
        assert kwargs == {"api_zone": "docs"}

    def test_positional_args_rejected(self, directive, view):
        with pytest.raises(TypeError):
            directive(self.mock_config, "public")
        self.mock_config.add_view.assert_not_called()
