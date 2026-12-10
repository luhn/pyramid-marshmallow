import json
from unittest.mock import Mock, sentinel

import pytest
import yaml
from apispec.exceptions import DuplicateComponentNameError
from apispec.ext.marshmallow import MarshmallowPlugin
from bs4 import BeautifulSoup
from marshmallow import Schema, fields
from pyramid.config import Configurator

from pyramid_marshmallow.openapi.spec import (
    SpecGenerator,
    create_spec,
    generate_html,
    generate_yaml,
    list_paths,
    merge_spec,
    schema_name_resolver,
    split_docstring,
)


class TestSchemaNameResolver:
    def call(self, schema):
        return schema_name_resolver(schema)

    def test_take_class_name(self):
        class ClassNameTest(Schema):
            id = fields.Integer()

        assert self.call(ClassNameTest) == "ClassNameTest"

    def test_take_instance_name(self):
        class InstanceNameTest(Schema):
            id = fields.Integer()

        assert self.call(InstanceNameTest()) == "InstanceNameTest"

    def test_strip_schema(self):
        class StripSchema(Schema):
            id = fields.Integer()

        assert self.call(StripSchema) == "Strip"

    def test_unregistered(self):
        MySchema = Schema.from_dict(
            {
                "id": fields.Integer(),
            }
        )

        assert self.call(MySchema) is False

    def test_only(self):
        class OnlyTest(Schema):
            id = fields.Integer()
            name = fields.String()

        assert self.call(OnlyTest(only=["name"])) is False

    def test_exclude(self):
        class ExcludeTest(Schema):
            id = fields.Integer()
            name = fields.String()

        assert self.call(ExcludeTest(exclude=["id"])) is False

    def test_partial(self):
        class PartialTest(Schema):
            id = fields.Integer()
            name = fields.String()

        assert self.call(PartialTest(partial=True)) == "PartialPartialTest"


class TestListPaths:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.config = Configurator()

    def call(self):
        self.config.commit()
        return [
            (path, method, intr["callable"])
            for path, method, intr in list_paths(
                self.config.registry.introspector
            )
        ]

    def test_route(self):
        def view(request):
            pass

        self.config.add_route("widgets", "/widgets")
        self.config.add_view(view, route_name="widgets", request_method="POST")
        assert self.call() == [("/widgets", "post", view)]

    def test_multiple_methods(self):
        def view(request):
            pass

        self.config.add_route("widgets", "/widgets")
        self.config.add_view(
            view, route_name="widgets", request_method=["PUT", "PATCH"]
        )
        assert sorted(self.call()) == [
            ("/widgets", "patch", view),
            ("/widgets", "put", view),
        ]

    def test_default_get(self):
        def view(request):
            pass

        self.config.add_route("widgets", "/widgets")
        self.config.add_view(view, route_name="widgets")
        assert self.call() == [("/widgets", "get", view)]

    def test_multiple_views_same_route(self):
        def post_view(request):
            pass

        def put_view(request):
            pass

        self.config.add_route("widgets", "/widgets")
        self.config.add_view(
            post_view, route_name="widgets", request_method="POST"
        )
        self.config.add_view(
            put_view, route_name="widgets", request_method="PUT"
        )
        assert self.call() == [
            ("/widgets", "post", post_view),
            ("/widgets", "put", put_view),
        ]

    def test_traversal(self):
        class Context:
            __path__ = "/widgets"

        def view(request):
            pass

        self.config.add_view(view, context=Context, name="list")
        assert self.call() == [("/widgets/list", "get", view)]

    def test_traversal_no_name(self):
        class Context:
            __path__ = "/widgets"

        def view(request):
            pass

        self.config.add_view(view, context=Context)
        assert self.call() == [("/widgets/", "get", view)]

    def test_traversal_no_path(self):
        class Context:
            pass

        def view(request):
            pass

        self.config.add_view(view, context=Context, name="list")
        assert self.call() == []

    def test_no_route_or_context(self):
        def view(request):
            pass

        self.config.add_view(view)
        assert self.call() == []

    def test_no_views(self):
        assert self.call() == []


class TestSplitDocstring:
    def call(self, docstring):
        return split_docstring(docstring)

    def test_none(self):
        assert self.call(None) == (None, None, {})

    def test_empty(self):
        assert self.call("") == (None, None, {})

    def test_whitespace_only(self):
        assert self.call("   \n\n   ") == (None, None, {})

    def test_summary_only(self):
        assert self.call("Get a widget.") == ("Get a widget.", None, {})

    def test_summary_and_description(self):
        docstring = """
        Get a widget.

        Fetches a single widget by its ID.
        Returns 404 if not found.

        """
        assert self.call(docstring) == (
            "Get a widget.",
            "Fetches a single widget by its ID.\nReturns 404 if not found.",
            {},
        )

    def test_description_preserves_relative_indent(self):
        docstring = """
        Summary.

        Some text:
            indented
        """
        assert self.call(docstring)[1] == "Some text:\n    indented"

    def test_summary_and_yaml(self):
        docstring = """
        Get a widget.
        ---
        tags:
            - widgets
        """
        assert self.call(docstring) == (
            "Get a widget.",
            None,
            {"tags": ["widgets"]},
        )

    def test_summary_description_and_yaml(self):
        docstring = """
        Get a widget.

        Fetches a single widget by its ID.

        ---
        responses:
            404:
                description: Not found
        """
        assert self.call(docstring) == (
            "Get a widget.",
            "Fetches a single widget by its ID.",
            {"responses": {404: {"description": "Not found"}}},
        )

    def test_summary_on_first_line(self):
        docstring = """Get a widget.

        Description.
        """
        assert self.call(docstring) == ("Get a widget.", "Description.", {})

    def test_yaml_only(self):
        docstring = """
        ---
        deprecated: true
        """
        assert self.call(docstring) == (None, None, {"deprecated": True})

    def test_empty_yaml(self):
        docstring = """
        Get a widget.
        ---
        """
        assert self.call(docstring) == ("Get a widget.", None, {})


class TestMergeSpec:
    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path):
        self.tmp_path = tmp_path

    def write(self, contents, name="merge.yaml"):
        path = self.tmp_path / name
        path.write_text(contents)
        return str(path)

    def test_file_path(self):
        mergefile = self.write("info:\n    description: My API\n")
        spec = {"info": {"title": "API", "version": "1.0"}}
        assert merge_spec(spec, mergefile) == {
            "info": {
                "title": "API",
                "version": "1.0",
                "description": "My API",
            },
        }

    def test_package_resource(self):
        spec = {"info": {"title": "API", "version": "1.0"}}
        assert merge_spec(spec, "tests.pkgs.mergespec:merge.yaml") == {
            "info": {
                "title": "API",
                "version": "1.0",
                "description": "My API",
            },
        }

    def test_merge_overrides_spec(self):
        mergefile = self.write("info:\n    title: Overridden\n")
        spec = {"info": {"title": "API", "version": "1.0"}}
        assert merge_spec(spec, mergefile) == {
            "info": {"title": "Overridden", "version": "1.0"},
        }

    def test_deep_merge(self):
        mergefile = self.write(
            """
            paths:
                /widgets:
                    get:
                        tags:
                            - widgets
            """
        )
        spec = {
            "paths": {
                "/widgets": {
                    "get": {"summary": "List widgets."},
                    "post": {"summary": "Create a widget."},
                },
                "/gadgets": {"get": {"summary": "List gadgets."}},
            },
        }
        assert merge_spec(spec, mergefile) == {
            "paths": {
                "/widgets": {
                    "get": {"summary": "List widgets.", "tags": ["widgets"]},
                    "post": {"summary": "Create a widget."},
                },
                "/gadgets": {"get": {"summary": "List gadgets."}},
            },
        }

    def test_lists_replaced(self):
        mergefile = self.write("tags:\n    - name: gadgets\n")
        spec = {"tags": [{"name": "widgets"}]}
        assert merge_spec(spec, mergefile) == {"tags": [{"name": "gadgets"}]}

    def test_new_top_level_keys(self):
        mergefile = self.write("servers:\n    - url: https://example.com\n")
        spec = {"openapi": "3.0.2"}
        assert merge_spec(spec, mergefile) == {
            "openapi": "3.0.2",
            "servers": [{"url": "https://example.com"}],
        }


class TestGenerateHtml:
    def call(self, spec):
        return BeautifulSoup(generate_html(spec), "html.parser")

    def test_title(self):
        spec = {"info": {"title": "Widget API", "version": "1.2.3"}}
        assert self.call(spec).title.string == "Widget API 1.2.3"

    def test_embeds_spec(self):
        spec = {
            "openapi": "3.0.2",
            "info": {"title": "Widget API", "version": "1.2.3"},
            "paths": {"/widgets": {"get": {"summary": "List widgets."}}},
        }
        el = self.call(spec).find("script", id="spec")
        assert el["type"] == "text/json"
        assert json.loads(el.string) == spec

    def test_spec_keys_sorted(self):
        spec = {
            "paths": {},
            "info": {"version": "1.0", "title": "API"},
            "openapi": "3.0.2",
        }
        el = self.call(spec).find("script", id="spec")
        assert el.string == (
            '{"info": {"title": "API", "version": "1.0"}, '
            '"openapi": "3.0.2", "paths": {}}'
        )

    def test_title_escaped(self):
        spec = {"info": {"title": "<b>Widgets</b> & Co", "version": "<1>"}}
        soup = self.call(spec)
        assert soup.title.string == "<b>Widgets</b> & Co <1>"
        assert soup.find("b") is None

    def test_spec_escaped(self):
        spec = {
            "info": {
                "title": "API",
                "version": "1.0",
                "description": "</script><script>alert(1)</script> & <!--",
            },
        }
        html = generate_html(spec)
        assert "</script><script>alert(1)" not in html
        assert "<!--" not in html
        soup = BeautifulSoup(html, "html.parser")
        assert json.loads(soup.find("script", id="spec").string) == spec
        assert not any(
            "alert(1)" in (el.string or "") and el.get("id") != "spec"
            for el in soup.find_all("script")
        )


class TestGenerateYaml:
    def call(self, spec):
        return generate_yaml(spec)

    def test_output(self):
        spec = {
            "openapi": "3.0.2",
            "info": {"title": "Widget API", "version": "1.0"},
            "tags": [{"name": "widgets"}],
        }
        assert self.call(spec) == (
            "openapi: 3.0.2\n"
            "info:\n"
            "  title: Widget API\n"
            "  version: '1.0'\n"
            "tags:\n"
            "- name: widgets\n"
        )

    def test_preserves_key_order(self):
        spec = {"paths": {}, "openapi": "3.0.2", "info": {}}
        keys = [line.split(":")[0] for line in self.call(spec).splitlines()]
        assert keys == ["paths", "openapi", "info"]

    def test_round_trip(self):
        spec = {
            "openapi": "3.0.2",
            "info": {
                "title": "Widget API",
                "version": "1.0",
                "description": "Multi-line\ndescription: with colons",
            },
            "paths": {
                "/widgets/{id}": {
                    "get": {
                        "responses": {
                            "200": {"description": "OK"},
                            "404": {"description": "Not found"},
                        },
                    },
                },
            },
        }
        assert yaml.safe_load(self.call(spec)) == spec


class WidgetSchema(Schema):
    id = fields.Integer()
    name = fields.String()


class TestCreateSpec:
    SETTINGS = {
        "openapi.title": "Widget API",
        "openapi.version": "1.0.0",
        "openapi.openapi_version": "3.0.2",
    }

    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path):
        self.tmp_path = tmp_path
        self.config = Configurator(settings=dict(self.SETTINGS))
        self.config.include("pyramid_marshmallow")

    def call(self, **kwargs):
        self.config.commit()
        return create_spec(self.config.registry, **kwargs)

    def add_view(self, view, path="/widgets", **kwargs):
        name = path + repr(kwargs.get("request_method"))
        self.config.add_route(name, path)
        self.config.add_view(view, route_name=name, **kwargs)

    def write(self, contents, name="merge.yaml"):
        path = self.tmp_path / name
        path.write_text(contents)
        return str(path)

    @pytest.mark.parametrize("key", list(SETTINGS))
    def test_required_settings(self, key):
        del self.config.registry.settings[key]
        with pytest.raises(ValueError, match=key):
            self.call()

    def test_settings(self):
        spec = self.call()
        assert spec["openapi"] == "3.0.2"
        assert spec["info"] == {"title": "Widget API", "version": "1.0.0"}

    def test_no_views(self):
        assert self.call()["paths"] == {}

    def test_default_operation(self):
        def view(request):
            pass

        self.add_view(view)
        assert self.call()["paths"] == {
            "/widgets": {
                "get": {
                    "parameters": [],
                    "responses": {"200": {"description": ""}},
                },
            },
        }

    def test_docstring(self):
        def view(request):
            """
            List widgets.

            Returns every widget.

            """

        self.add_view(view)
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["summary"] == "List widgets."
        assert op["description"] == "Returns every widget."

    def test_query_params(self):
        def view(request):
            pass

        self.add_view(view, validate=WidgetSchema, request_method="GET")
        op = self.call()["paths"]["/widgets"]["get"]
        assert "requestBody" not in op
        assert op["parameters"] == [
            {
                "in": "query",
                "name": "id",
                "required": False,
                "schema": {"type": "integer"},
            },
            {
                "in": "query",
                "name": "name",
                "required": False,
                "schema": {"type": "string"},
            },
        ]

    def test_request_body(self):
        def view(request):
            pass

        self.add_view(view, validate=WidgetSchema, request_method="POST")
        spec = self.call()
        op = spec["paths"]["/widgets"]["post"]
        assert op["parameters"] == []
        assert op["requestBody"] == {
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/Widget"},
                },
            },
        }
        assert "Widget" in spec["components"]["schemas"]

    def test_response_body(self):
        def view(request):
            pass

        self.add_view(view, marshal=WidgetSchema, renderer="json")
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["responses"] == {
            "200": {
                "description": "",
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Widget"},
                    },
                },
            },
        }

    def test_url_params(self):
        class Context:
            __path__ = "/widgets/{widgetId}"
            __params__ = [{"name": "widgetId", "schema": {"type": "integer"}}]

        def view(request):
            pass

        self.config.add_view(view, context=Context)
        op = self.call()["paths"]["/widgets/{widgetId}/"]["get"]
        assert op["parameters"] == [
            {
                "name": "widgetId",
                "schema": {"type": "integer"},
                "in": "path",
                "required": True,
            },
        ]

    def add_route_view(self, pattern, **route_kwargs):
        def view(request):
            pass

        self.config.add_route("widget", pattern, **route_kwargs)
        self.config.add_view(view, route_name="widget")

    def test_route_params_schema(self):
        class ParamsSchema(Schema):
            widget_id = fields.Int(data_key="widgetId")
            slug = fields.Str()

        self.add_route_view(
            "/widgets/{widgetId}/{slug}", api_params=ParamsSchema
        )
        op = self.call()["paths"]["/widgets/{widgetId}/{slug}"]["get"]
        assert op["parameters"] == [
            {
                "in": "path",
                "name": "widgetId",
                "required": True,
                "schema": {"type": "integer"},
            },
            {
                "in": "path",
                "name": "slug",
                "required": True,
                "schema": {"type": "string"},
            },
        ]

    def test_route_params_dict(self):
        self.add_route_view(
            "/widgets/{widgetId}",
            api_params={
                "widgetId": fields.Int(metadata={"description": "The widget."})
            },
        )
        spec = self.call()
        op = spec["paths"]["/widgets/{widgetId}"]["get"]
        assert op["parameters"] == [
            {
                "in": "path",
                "name": "widgetId",
                "required": True,
                "description": "The widget.",
                "schema": {"type": "integer"},
            },
        ]
        assert "schemas" not in spec.get("components", {})

    def test_route_params_list(self):
        params = [{"name": "widgetId", "schema": {"type": "integer"}}]
        self.add_route_view("/widgets/{widgetId}", api_params=params)
        op = self.call()["paths"]["/widgets/{widgetId}"]["get"]
        assert op["parameters"] == [
            {
                "name": "widgetId",
                "schema": {"type": "integer"},
                "in": "path",
                "required": True,
            },
        ]
        assert params == [{"name": "widgetId", "schema": {"type": "integer"}}]

    def test_route_other_predicates(self):
        self.add_route_view("/widgets", request_method="GET")
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["parameters"] == []

    def test_fill_path_params(self):
        self.add_route_view("/widgets/{widgetId}")
        op = self.call()["paths"]["/widgets/{widgetId}"]["get"]
        assert op["parameters"] == [
            {
                "name": "widgetId",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ]

    def test_fill_path_params_partial(self):
        self.add_route_view(
            "/widgets/{widgetId}/parts/{partId}",
            api_params=[{"name": "widgetId", "schema": {"type": "integer"}}],
        )
        path = "/widgets/{widgetId}/parts/{partId}"
        op = self.call()["paths"][path]["get"]
        assert [p["name"] for p in op["parameters"]] == ["widgetId", "partId"]
        assert op["parameters"][0]["schema"] == {"type": "integer"}
        assert op["parameters"][1]["schema"] == {"type": "string"}

    def test_fill_path_params_traversal(self):
        class Context:
            __path__ = "/widgets/{widgetId}"

        def view(request):
            pass

        self.config.add_view(view, context=Context)
        op = self.call()["paths"]["/widgets/{widgetId}/"]["get"]
        assert [p["name"] for p in op["parameters"]] == ["widgetId"]

    def test_route_pattern_regex(self):
        self.add_route_view(r"/widgets/{widgetId:\d{1,5}}")
        paths = self.call()["paths"]
        assert list(paths) == ["/widgets/{widgetId}"]
        params = paths["/widgets/{widgetId}"]["get"]["parameters"]
        assert [p["name"] for p in params] == ["widgetId"]

    def test_fill_path_params_after_docstring(self):
        def view(request):
            """
            Get a widget.

            ---
            parameters:
                - name: widgetId
                  in: path
                  required: true
                  schema:
                      type: integer
                - name: q
                  in: query
            """

        self.config.add_route(
            "widget",
            "/widgets/{widgetId}/{slug}",
            api_params=[{"name": "slug"}],
        )
        self.config.add_view(view, route_name="widget")
        op = self.call()["paths"]["/widgets/{widgetId}/{slug}"]["get"]
        assert op["parameters"] == [
            {
                "name": "widgetId",
                "in": "path",
                "required": True,
                "schema": {"type": "integer"},
            },
            {"name": "q", "in": "query"},
            {
                "name": "slug",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ]

    def test_tag_name(self):
        class Context:
            __path__ = "/widgets"
            __tag__ = "widgets"

        def view(request):
            pass

        self.config.add_view(view, context=Context)
        spec = self.call()
        assert spec["paths"]["/widgets/"]["get"]["tags"] == ["widgets"]
        assert "tags" not in spec

    def test_tag_dict(self):
        tag = {"name": "widgets", "description": "Things."}

        class Container:
            __path__ = "/widgets"
            __tag__ = tag

        class Item:
            __path__ = "/widgets/{widgetId}"
            __tag__ = tag

        def view(request):
            pass

        self.config.add_view(view, context=Container)
        self.config.add_view(view, context=Item)
        spec = self.call()
        assert spec["tags"] == [tag]
        assert spec["paths"]["/widgets/"]["get"]["tags"] == ["widgets"]
        assert spec["paths"]["/widgets/{widgetId}/"]["get"]["tags"] == [
            "widgets"
        ]

    def test_no_context_attributes(self):
        class Context:
            __path__ = "/widgets"

        def view(request):
            pass

        self.config.add_view(view, context=Context)
        op = self.call()["paths"]["/widgets/"]["get"]
        assert op["parameters"] == []
        assert "tags" not in op

    def test_docstring_yaml_merged(self):
        def view(request):
            """
            Create a widget.
            ---
            responses:
                "201":
                    description: Created.
            """

        self.add_view(
            view,
            validate=WidgetSchema,
            marshal=WidgetSchema,
            request_method="POST",
        )
        op = self.call()["paths"]["/widgets"]["post"]
        assert op["responses"]["201"] == {"description": "Created."}
        assert "200" in op["responses"]
        assert "requestBody" in op

    def test_api_spec_merged_over_docstring(self):
        def view(request):
            """
            List widgets.
            ---
            summary: From YAML.
            deprecated: true
            """

        self.add_view(
            view, api_spec={"summary": "From api_spec.", "tags": ["x"]}
        )
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["summary"] == "From api_spec."
        assert op["deprecated"] is True
        assert op["tags"] == ["x"]

    def test_custom_response_suppresses_default(self):
        def view(request):
            """
            ---
            responses:
                "204":
                    description: No content.
            """

        self.add_view(view)
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["responses"] == {"204": {"description": "No content."}}

    def test_multiple_methods(self):
        def view(request):
            pass

        self.add_view(view, request_method=("GET", "POST"))
        assert set(self.call()["paths"]["/widgets"]) == {"get", "post"}

    ## Test `api_operation_id`

    def test_operation_id_absent(self):
        def view(request):
            pass

        self.add_view(view)
        assert "operationId" not in self.call()["paths"]["/widgets"]["get"]

    def test_operation_id_string(self):
        def view(request):
            pass

        self.add_view(view, api_operation_id="listWidgets")
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["operationId"] == "listWidgets"

    def test_operation_id_string_single_method(self):
        def view(request):
            pass

        self.add_view(view, request_method="POST", api_operation_id="create")
        op = self.call()["paths"]["/widgets"]["post"]
        assert op["operationId"] == "create"

    def test_operation_id_string_multiple_methods(self):
        def view(request):
            pass

        self.add_view(
            view, request_method=("GET", "POST"), api_operation_id="widgets"
        )
        with pytest.raises(ValueError, match="api_operation_id"):
            self.call()

    def test_operation_id_dict(self):
        def view(request):
            pass

        self.add_view(
            view,
            request_method=("GET", "POST", "PUT"),
            api_operation_id={"GET": "getWidget", "post": "createWidget"},
        )
        ops = self.call()["paths"]["/widgets"]
        assert ops["get"]["operationId"] == "getWidget"
        assert ops["post"]["operationId"] == "createWidget"
        assert "operationId" not in ops["put"]

    def test_operation_id_overridden_by_api_spec(self):
        def view(request):
            pass

        self.add_view(
            view,
            api_operation_id="listWidgets",
            api_spec={"operationId": "override"},
        )
        op = self.call()["paths"]["/widgets"]["get"]
        assert op["operationId"] == "override"

    def test_operation_id_duplicate(self):
        def view(request):
            pass

        self.add_view(view, path="/a", api_operation_id="dup")
        self.add_view(view, path="/b", api_operation_id="dup")
        with pytest.raises(ValueError, match="Duplicate operation ID 'dup'"):
            self.call()

    def test_operation_id_duplicate_from_api_spec(self):
        def view(request):
            pass

        self.add_view(view, path="/a", api_operation_id="dup")
        self.add_view(view, path="/b", api_spec={"operationId": "dup"})
        with pytest.raises(ValueError, match="Duplicate operation ID"):
            self.call()

    def test_operation_id_duplicate_from_docstring(self):
        def view(request):
            """
            ---
            operationId: dup
            """

        self.add_view(view, path="/a")
        self.add_view(view, path="/b")
        with pytest.raises(ValueError, match="Duplicate operation ID"):
            self.call()

    ## Test `add_openapi_schema`

    WIDGET_COMPONENT = {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "name": {"type": "string"},
        },
        "additionalProperties": False,
    }

    def schemas(self, **kwargs):
        return self.call(**kwargs).get("components", {}).get("schemas", {})

    def test_schema_class(self):
        self.config.add_openapi_schema(WidgetSchema)
        assert self.schemas() == {"Widget": self.WIDGET_COMPONENT}

    def test_schema_instance(self):
        self.config.add_openapi_schema(WidgetSchema())
        assert self.schemas() == {"Widget": self.WIDGET_COMPONENT}

    def test_schema_name(self):
        self.config.add_openapi_schema(WidgetSchema, name="Gadget")
        assert self.schemas() == {"Gadget": self.WIDGET_COMPONENT}

    def test_schema_dict(self):
        self.config.add_openapi_schema(
            {"id": fields.Integer(), "name": fields.String()}, name="Gadget"
        )
        assert self.schemas() == {"Gadget": self.WIDGET_COMPONENT}

    def test_schema_dict_no_name(self):
        self.config.add_openapi_schema({"id": fields.Integer()})
        with pytest.raises(ValueError, match="Cannot determine a name"):
            self.call()

    def test_schema_duplicate_name(self):
        self.config.add_openapi_schema(WidgetSchema)
        self.config.add_openapi_schema({"id": fields.Integer()}, name="Widget")
        with pytest.raises(DuplicateComponentNameError):
            self.call()

    def test_schema_shared_with_view(self):
        def view(request):
            pass

        self.config.add_openapi_schema(WidgetSchema)
        self.add_view(view, marshal=WidgetSchema)
        spec = self.call()
        assert spec["components"]["schemas"] == {
            "Widget": self.WIDGET_COMPONENT
        }
        response = spec["paths"]["/widgets"]["get"]["responses"]["200"]
        assert response["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/Widget"
        }

    @pytest.mark.parametrize(
        "schema_zone,zone,included",
        [
            (None, None, True),
            (None, "public", False),
            ("public", None, True),
            ("public", "public", True),
            ("public", "internal", False),
        ],
    )
    def test_schema_zone(self, schema_zone, zone, included):
        self.config.add_openapi_schema(WidgetSchema, zone=schema_zone)
        assert ("Widget" in self.schemas(zone=zone)) is included

    def test_operation_id_duplicate_across_zones(self):
        def view(request):
            pass

        self.add_view(view, path="/a", api_zone="public", api_operation_id="x")
        self.add_view(view, path="/b", api_zone="admin", api_operation_id="x")
        assert list(self.call(zone="public")["paths"]) == ["/a"]
        assert list(self.call(zone="admin")["paths"]) == ["/b"]

    ## Test `zone` argument

    def test_zone_no_zone_set(self):
        def view(request):
            pass

        self.add_view(view, path="/public", api_zone="public")
        self.add_view(view, path="/admin", api_zone="admin")
        self.add_view(view, path="/none")
        assert set(self.call()["paths"]) == {"/public", "/admin", "/none"}

    @pytest.mark.parametrize(
        "zone, expected", [("public", "/public"), ("admin", "/admin")]
    )
    def test_zone_filter(self, zone, expected):
        def view(request):
            pass

        self.add_view(view, path="/public", api_zone="public")
        self.add_view(view, path="/admin", api_zone="admin")
        self.add_view(view, path="/none")
        assert list(self.call(zone=zone)["paths"]) == [expected]

    def test_zone_excludes_empty_paths(self):
        # Regression:  Paths with no views in the zone used to be included
        # in the spec with no operations.
        def view(request):
            pass

        self.add_view(view, path="/admin", api_zone="admin")
        self.add_view(view, path="/none")
        assert self.call(zone="public")["paths"] == {}

    def test_zone_partial_path(self):
        def view(request):
            pass

        self.add_view(
            view, path="/widgets", request_method="GET", api_zone="public"
        )
        self.add_view(
            view, path="/widgets", request_method="POST", api_zone="admin"
        )
        paths = self.call(zone="public")["paths"]
        assert list(paths) == ["/widgets"]
        assert list(paths["/widgets"]) == ["get"]

    @pytest.mark.parametrize("zone", [None, "public"])
    def test_zone_excluded(self, zone):
        def view(request):
            pass

        self.add_view(view, path="/public", api_zone="public")
        self.add_view(view, path="/hidden", api_zone=False)
        assert list(self.call(zone=zone)["paths"]) == ["/public"]

    ## Test `merge_argument`

    def test_merge_argument(self):
        mergefile = self.write("info:\n    description: My API\n")
        assert self.call(merge=mergefile)["info"]["description"] == "My API"

    def test_merge_argument_list(self):
        first = self.write("info:\n    description: First\n", "a.yaml")
        second = self.write("info:\n    termsOfService: Terms\n", "b.yaml")
        info = self.call(merge=[first, second])["info"]
        assert info["description"] == "First"
        assert info["termsOfService"] == "Terms"

    def test_merge_setting_string(self):
        first = self.write("info:\n    description: First\n", "a.yaml")
        second = self.write("info:\n    termsOfService: Terms\n", "b.yaml")
        self.config.registry.settings["openapi.merge"] = f"{first}, {second}"
        info = self.call()["info"]
        assert info["description"] == "First"
        assert info["termsOfService"] == "Terms"

    def test_merge_setting_list(self):
        mergefile = self.write("info:\n    description: My API\n")
        self.config.registry.settings["openapi.merge"] = [mergefile]
        assert self.call()["info"]["description"] == "My API"

    def test_merge_setting_applied_after_argument(self):
        argument = self.write("info:\n    description: Arg\n", "a.yaml")
        setting = self.write("info:\n    description: Setting\n", "b.yaml")
        self.config.registry.settings["openapi.merge"] = setting
        spec = self.call(merge=argument)
        assert spec["info"]["description"] == "Setting"

    ## Test plugins

    def test_plugin_hook(self):
        calls = []

        def hook(registry, spec, plugin):
            calls.append((registry, plugin))
            spec.components.schema("Widget", schema=WidgetSchema)

        self.config.registry.settings["openapi.plugin_hook"] = hook
        spec = self.call()
        [(registry, plugin)] = calls
        assert registry is self.config.registry
        assert type(plugin) is MarshmallowPlugin
        assert "Widget" in spec["components"]["schemas"]

    def test_plugin(self):
        plugin = Mock(wraps=MarshmallowPlugin)
        self.config.registry.settings["openapi.plugin"] = plugin
        self.call()
        plugin.assert_called_once_with(
            schema_name_resolver=schema_name_resolver
        )


class TestSpecGenerator:
    @pytest.fixture(autouse=True)
    def _setup(self):
        self.create_spec = Mock(side_effect=self._create_spec)
        self.specs = []
        self.generator = SpecGenerator(
            sentinel.registry, create_spec=self.create_spec
        )

    def _create_spec(self, registry, zone, merge):
        spec = {"zone": zone}
        self.specs.append(spec)
        return spec

    def test_call(self):
        result = self.generator("public", ["a.yaml", "b.yaml"])
        self.create_spec.assert_called_once_with(
            sentinel.registry, zone="public", merge=("a.yaml", "b.yaml")
        )
        assert result is self.specs[0]

    @pytest.mark.parametrize("merge", [None, [], ()])
    def test_no_merge(self, merge):
        self.generator(None, merge)
        self.create_spec.assert_called_once_with(
            sentinel.registry, zone=None, merge=()
        )

    def test_cached(self):
        first = self.generator("public", ["a.yaml"])
        second = self.generator("public", ["a.yaml"])
        assert first is second
        assert self.create_spec.call_count == 1

    def test_cached_empty_merge(self):
        first = self.generator(None, None)
        second = self.generator(None, [])
        assert first is second
        assert self.create_spec.call_count == 1

    @pytest.mark.parametrize(
        "args",
        [
            ("admin", ["a.yaml"]),
            ("public", ["b.yaml"]),
            ("public", ["a.yaml", "b.yaml"]),
            ("public", None),
            (None, ["a.yaml"]),
        ],
    )
    def test_cache_key(self, args):
        first = self.generator("public", ["a.yaml"])
        second = self.generator(*args)
        assert first is not second
        assert self.create_spec.call_count == 2

    def test_cache_per_generator(self):
        other = SpecGenerator(
            sentinel.other_registry, create_spec=self.create_spec
        )
        first = self.generator("public", None)
        second = other("public", None)
        assert first is not second
        assert self.create_spec.call_count == 2
        self.create_spec.assert_called_with(
            sentinel.other_registry, zone="public", merge=()
        )

    def test_default_create_spec(self):
        assert SpecGenerator(sentinel.registry).create_spec is create_spec
