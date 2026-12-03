import json

import pytest
import yaml
from bs4 import BeautifulSoup
from pyramid.config import Configurator
from webtest import TestApp

from pyramid_marshmallow.openapi.spec import create_spec


class TestBasicApp:
    @pytest.fixture(autouse=True)
    def _setup(self):
        config = Configurator(
            settings={
                "openapi.title": "Albums",
                "openapi.version": "1.0.0",
                "openapi.openapi_version": "3.0.2",
            }
        )
        config.include("tests.pkgs.basicapp")
        config.commit()
        self.spec = create_spec(config.registry)

    def test_settings(self):
        assert self.spec["openapi"] == "3.0.2"
        assert self.spec["info"] == {"title": "Albums", "version": "1.0.0"}

    def test_schema(self):
        assert self.spec["components"]["schemas"]["Album"] == {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "release_date": {
                    "type": "string",
                    "format": "date",
                    "nullable": True,
                },
                "artists": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        }

    def test_view(self):
        assert self.spec["paths"]["/marshal"] == {
            "get": {
                "summary": (
                    "Returns JSON-serialized information about the album."
                ),
                "parameters": [],
                "responses": {
                    "200": {
                        "description": "",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "$ref": "#/components/schemas/Album",
                                },
                            },
                        },
                    },
                },
            },
        }


class TestTraversalApp:
    @pytest.fixture(autouse=True)
    def _setup(self):
        config = Configurator(
            settings={
                "openapi.title": "Albums",
                "openapi.version": "1.0.0",
                "openapi.openapi_version": "3.0.2",
            }
        )
        config.include("tests.pkgs.traversal")
        config.commit()
        self.spec = create_spec(config.registry)

    def test_settings(self):
        assert self.spec["openapi"] == "3.0.2"
        assert self.spec["info"] == {"title": "Albums", "version": "1.0.0"}

    def test_schema(self):
        assert self.spec["components"]["schemas"]["Album"] == {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "readOnly": True},
                "title": {"type": "string"},
                "release_date": {
                    "type": "string",
                    "format": "date",
                    "nullable": True,
                },
                "artists": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        }

    def test_view(self):
        assert self.spec["paths"]["/album/{albumId}/"]["post"] == {
            "parameters": [
                {
                    "name": "albumId",
                    "description": "The ID of the album.",
                    "schema": {"type": "integer"},
                    "in": "path",
                    "required": True,
                },
            ],
            "tags": ["album"],
            "requestBody": {
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Album"},
                    },
                },
            },
            "responses": {
                "200": {
                    "description": "",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/Album"},
                        },
                    },
                },
            },
        }


class TestSpecViews:
    @pytest.fixture(autouse=True)
    def _setup(self):
        config = Configurator(
            settings={
                "openapi.title": "Widgets",
                "openapi.version": "1.0.0",
                "openapi.openapi_version": "3.0.2",
            }
        )
        config.include("pyramid_marshmallow")
        config.include("pyramid_marshmallow.openapi")

        def list_widgets(request):
            """List widgets."""

        def delete_widget(request):
            """Delete a widget."""

        config.add_route("widgets", "/widgets")
        config.add_view(list_widgets, route_name="widgets", api_zone="public")
        config.add_route("widget", "/widgets/{id}")
        config.add_view(
            delete_widget,
            route_name="widget",
            request_method="DELETE",
            api_zone="admin",
        )

        config.add_route("json", "/spec.json")
        config.add_openapi_json_view(route_name="json")
        config.add_route("html", "/spec.html")
        config.add_openapi_html_view(route_name="html")
        config.add_route("yaml", "/spec.yaml")
        config.add_openapi_yaml_view(route_name="yaml")
        config.add_route("public", "/public.json")
        config.add_openapi_json_view(zone="public", route_name="public")
        config.add_route("merge", "/merge.json")
        config.add_openapi_json_view(
            merge="tests.pkgs.mergespec:merge.yaml", route_name="merge"
        )

        self.app = TestApp(config.make_wsgi_app())

    def test_json(self):
        response = self.app.get("/spec.json")
        assert response.headers["Content-Type"] == "application/json"
        spec = response.json
        assert spec["info"] == {"title": "Widgets", "version": "1.0.0"}
        assert "/widgets" in spec["paths"]
        assert "/widgets/{id}" in spec["paths"]
        assert spec["paths"]["/widgets"]["get"]["summary"] == "List widgets."
        assert (
            spec["paths"]["/widgets/{id}"]["delete"]["summary"]
            == "Delete a widget."
        )

    def test_json_pretty(self):
        spec = self.app.get("/spec.json").json
        response = self.app.get("/spec.json?pretty")
        assert response.text == json.dumps(spec, indent=2)

    def test_html(self):
        spec = self.app.get("/spec.json").json
        response = self.app.get("/spec.html")
        assert response.content_type == "text/html"
        soup = BeautifulSoup(response.text, "html.parser")
        assert soup.title.string == "Widgets 1.0.0"
        assert json.loads(soup.find("script", id="spec").string) == spec

    def test_yaml(self):
        spec = self.app.get("/spec.json").json
        response = self.app.get("/spec.yaml")
        assert response.content_type == "text/yaml"
        assert yaml.safe_load(response.text) == spec

    def test_zone(self):
        spec = self.app.get("/public.json").json
        assert list(spec["paths"]) == ["/widgets"]

    def test_merge(self):
        spec = self.app.get("/merge.json").json
        assert spec["info"]["description"] == "My API"
        assert spec["info"]["title"] == "Widgets"
