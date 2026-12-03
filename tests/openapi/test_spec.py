import json

import pytest
import yaml
from bs4 import BeautifulSoup
from marshmallow import Schema, fields
from pyramid.config import Configurator

from pyramid_marshmallow.openapi.spec import (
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
