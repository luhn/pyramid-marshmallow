import json

import pytest
import yaml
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


class TestUrlDispatchApp:
    @pytest.fixture(autouse=True)
    def _setup(self):
        config = Configurator(
            settings={
                "openapi.title": "Albums",
                "openapi.version": "1.0.0",
                "openapi.openapi_version": "3.0.2",
            }
        )
        config.include("tests.pkgs.urldispatch")
        config.commit()
        self.spec = create_spec(config.registry)
        self.app = TestApp(config.make_wsgi_app())

    def test_paths(self):
        assert sorted(self.spec["paths"]) == [
            "/album/{albumId}",
            "/album/{albumId}/like",
            "/album/{albumId}/track/{trackNumber}",
            "/artist/{artistId}",
        ]

    def test_schemas(self):
        # Parameter schemas are documented inline, not as components.
        assert list(self.spec["components"]["schemas"]) == ["Album"]

    def test_schema_params(self):
        assert self.spec["paths"]["/album/{albumId}"] == {
            "get": {
                "summary": "Get an album.",
                "parameters": [
                    {
                        "in": "path",
                        "name": "albumId",
                        "description": "The ID of the album.",
                        "required": True,
                        "schema": {"type": "integer"},
                    },
                ],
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
            "post": {
                "summary": "Update an album.",
                "parameters": [
                    {
                        "in": "path",
                        "name": "albumId",
                        "description": "The ID of the album.",
                        "required": True,
                        "schema": {"type": "integer"},
                    },
                ],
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
                                "schema": {
                                    "$ref": "#/components/schemas/Album",
                                },
                            },
                        },
                    },
                },
            },
        }

    def test_dict_params(self):
        path = "/album/{albumId}/track/{trackNumber}"
        assert self.spec["paths"][path]["get"]["parameters"] == [
            {
                "in": "path",
                "name": "albumId",
                "description": "The ID of the album.",
                "required": True,
                "schema": {"type": "integer"},
            },
            {
                "in": "path",
                "name": "trackNumber",
                "description": "The track's position.",
                "required": True,
                "schema": {"type": "integer"},
            },
        ]

    def test_list_params(self):
        op = self.spec["paths"]["/artist/{artistId}"]["get"]
        assert op["parameters"] == [
            {
                "name": "artistId",
                "description": "The artist's slug.",
                "schema": {"type": "string", "pattern": "^[a-z-]+$"},
                "in": "path",
                "required": True,
            },
        ]

    def test_undeclared_params(self):
        op = self.spec["paths"]["/album/{albumId}/like"]["post"]
        assert op["parameters"] == [
            {
                "name": "albumId",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ]
        assert list(op["responses"]) == ["201"]

    def test_requests(self):
        assert self.app.get("/album/5").json == {
            "id": 5,
            "title": "Hunky Dory",
            "release_date": "1971-12-17",
        }
        assert self.app.post_json("/album/5", {"title": "Low"}).json == {
            "id": 5,
            "title": "Low",
        }
        self.app.get("/album/hunky-dory", status=404)
        assert self.app.get("/album/5/track/3").json == {
            "album": 5,
            "track": 3,
        }
        assert self.app.get("/artist/david-bowie").json == {
            "artist": "david-bowie",
        }
        self.app.post("/album/5/like", status=201)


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
        assert list(spec["paths"]) == ["/widgets", "/widgets/{id}"]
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
        soup = response.html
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
