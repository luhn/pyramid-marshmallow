import functools
import html
import importlib.resources
import json
import re

from pyramid.path import DottedNameResolver
from zope.interface import Interface, implementer

from pyramid_marshmallow import ApiParamsPredicate, ensure_schema

try:
    import yaml
    from apispec import APISpec, utils, yaml_utils
    from apispec.ext.marshmallow.common import (
        resolve_schema_cls,
        resolve_schema_instance,
    )
except ImportError:  # pragma: no cover
    raise ImportError(
        "You must have the `apispec` package installed to use this feature.  "
        "You can install it with `pip install pyramid_marshmallow[openapi]."
    )


# Matches a ``{name}`` or ``{name:regex}`` placeholder in a route pattern.
# Copied from ``pyramid.urldispatch.route_re``.
PLACEHOLDER_RE = re.compile(r"(\{[_a-zA-Z][^{}]*(?:\{[^{}]*\}[^{}]*)*\})")


def _placeholder_name(placeholder):
    return placeholder[1:-1].split(":", 1)[0].strip()


def schema_name_resolver(schema):
    """
    Determine a name for the schema.  Takes the class name by default,
    stripping the ``Schema`` suffix if necessary.  Returns false for schemas
    that should not be named in the spec, such as unregistered schemas created
    by ``Schema.from_dict``.
    """
    cls = resolve_schema_cls(schema)
    instance = resolve_schema_instance(schema)
    name = cls.__name__
    if not cls.opts.register:
        # Unregistered schemas are put inline.
        return False
    if instance.only or instance.exclude:
        # If schema includes only select fields, treat it as nonce
        return False
    if name.endswith("Schema"):
        name = name[:-6] or name
    if instance.partial:
        name = "Partial" + name
    return name


def list_paths(introspector):
    """
    Iterate over the views registered with a Pyramid introspector
    (``registry.introspector``) and yield a ``(path, method, introspectable)``
    tuple for each HTTP method each view accepts.

    ``path`` is the URL path for the view:  the route pattern for URL dispatch
    views, with any ``{name:regex}`` placeholders reduced to ``{name}``, or
    ``context.__path__ + "/" + view_name`` for traversal views.
    Views for which no path can be determined are skipped.

    ``method`` is the lowercase HTTP method.  Views without a
    ``request_method`` predicate are treated as ``GET`` only.

    ``introspectable`` is the view's introspectable.

    """
    for item in introspector.get_category("views", default=[]):
        introspectable = item["introspectable"]
        path = _make_path(introspector, introspectable)
        if path is None:
            continue
        methods = introspectable["request_methods"] or ["GET"]
        if isinstance(methods, str):
            methods = [methods]
        for method in methods:
            yield path, method.lower(), introspectable


def _make_path(introspector, introspectable):
    if introspectable["route_name"]:
        route = introspector.get("routes", introspectable["route_name"])
        return PLACEHOLDER_RE.sub(
            lambda m: "{" + _placeholder_name(m.group(0)) + "}",
            route["pattern"],
        )
    elif introspectable["context"]:
        context = introspectable["context"]
        base = getattr(context, "__path__", None)
        if base is None:
            return None
        else:
            return base + "/" + (introspectable["name"] or "")
    else:
        return None


def split_docstring(docstring):
    """
    Split a view's docstring into a summary, description, and OpenAPI
    operation overrides.

    The docstring is dedented, then divided at the first line beginning with
    "---".  Above the delimiter, the first line is the summary and the
    remaining lines are the description.  Everything from the delimiter on is
    parsed as YAML.  For example::

        Get a widget.

        Fetches a single widget by its ID.

        ---
        tags:
            - widgets

    produces ``("Get a widget.", "Fetches a single widget by its ID.",
    {"tags": ["widgets"]})``.

    :param docstring:  The docstring to split.  May be ``None``.
    :returns:  A ``(summary, description, operation)`` tuple.  ``summary``
        and ``description`` are ``None`` if absent or blank.  ``operation``
        is the parsed YAML, or an empty dict if there is no YAML.

    """
    split_lines = utils.trim_docstring(docstring).split("\n")

    # Cut YAML from rest of docstring
    for index, line in enumerate(split_lines):
        line = line.strip()
        if line.startswith("---"):
            cut_from = index
            break
    else:
        cut_from = len(split_lines)

    if cut_from > 0:
        summary = split_lines[0].strip() or None
    else:
        summary = None
    docs = "\n".join(split_lines[1:cut_from]).strip() or None
    yaml_string = "\n".join(split_lines[cut_from:])
    parsed = yaml.safe_load(yaml_string) if yaml_string else None
    return summary, docs, parsed or dict()


def create_spec(registry, zone=None, merge=None):
    """
    Generate an OpenAPI spec from the views registered with a Pyramid
    application.

    Each view found by :func:`list_paths` becomes an operation.  The
    operation's summary and description come from the view callable's
    docstring.  The view's ``validate`` schema describes the query
    parameters for ``GET`` views and the request body otherwise, and its
    ``marshal`` schema describes the response body.  Path parameters and
    tags come from the context's ``__params__`` and ``__tag__`` attributes.
    For URL dispatch, path parameters come from the route's ``api_params``
    argument.  Any path placeholder left undeclared after all merges is
    documented as a required string parameter.
    The ``operationId`` comes from the view's ``api_operation_id`` argument,
    either a string or a dict mapping HTTP methods to operation IDs.
    The YAML section of the docstring is then merged over the operation,
    followed by the view's ``api_spec`` argument.

    Schemas added with ``config.add_openapi_schema`` are added to
    ``components.schemas`` before any operations, so views using the same
    schema reference the existing component.

    The spec is configured with these settings:

    - ``openapi.title``, ``openapi.version`` and ``openapi.openapi_version``
      (required):  The spec's title, API version and OpenAPI version.
    - ``openapi.plugin``:  The dotted name of the apispec marshmallow plugin
      class.  Defaults to ``apispec.ext.marshmallow.MarshmallowPlugin``.
    - ``openapi.plugin_hook``:  The dotted name of a function called as
      ``hook(registry, spec, marshmallow_plugin)`` before any paths are
      added.
    - ``openapi.merge``:  YAML files to merge into the spec, as a list or a
      comma-separated string.  See :func:`merge_spec`.

    :param registry:  The Pyramid application registry.
    :param zone:  If given, include only the views whose ``api_zone``
        matches it.  Views with ``api_zone=False`` are always excluded.
    :param merge:  A YAML file, or a list of them, to merge into the spec
        before those in the ``openapi.merge`` setting.
    :returns:  The spec, as a dict.
    :raises ValueError:  If a required setting is missing, if
        ``api_operation_id`` is a string on a view with multiple request
        methods, if two operations in the spec share an ``operationId``, or
        if a schema added with ``config.add_openapi_schema`` has no name.

    """
    settings = registry.settings
    REQUIRED_SETTINGS = [
        "openapi.title",
        "openapi.version",
        "openapi.openapi_version",
    ]
    for key in REQUIRED_SETTINGS:
        if key not in settings:
            raise ValueError(f"`{key}` setting is required.")

    name_resolver = DottedNameResolver()
    MarshmallowPlugin = name_resolver.maybe_resolve(
        settings.get(
            "openapi.plugin", "apispec.ext.marshmallow.MarshmallowPlugin"
        )
    )
    marshmallow_plugin = MarshmallowPlugin(
        schema_name_resolver=schema_name_resolver
    )
    spec = APISpec(
        title=settings["openapi.title"],
        version=settings["openapi.version"],
        openapi_version=settings["openapi.openapi_version"],
        plugins=[marshmallow_plugin],
    )
    plugin_hook = settings.get("openapi.plugin_hook")
    if plugin_hook:
        plugin_hook = name_resolver.maybe_resolve(plugin_hook)
        plugin_hook(registry, spec, marshmallow_plugin)
    _add_schemas(spec, registry, zone)
    operation_ids = dict()
    for path, method, view in list_paths(registry.introspector):
        api_zone = view.get("api_zone")
        if api_zone is False:
            continue
        if zone is not None and zone != api_zone:
            continue
        summary, descr, user_op = split_docstring(view["callable"].__doc__)
        op = {
            "responses": dict(),
            "parameters": [],
        }
        if summary:
            op["summary"] = summary
        if descr:
            op["description"] = descr
        _set_operation_id(op, method, view)
        _set_url_params(spec, op, view)
        _set_route_params(
            op, view, registry.introspector, marshmallow_plugin.converter
        )
        if "validate" in view:
            if method == "get":
                _set_query_params(spec, op, view)
            else:
                _set_request_body(spec, op, view)
        if "marshal" in view:
            _set_response_body(spec, op, view)
        _set_tag(spec, op, view)
        final_op = utils.deepupdate(op, user_op)
        final_op = utils.deepupdate(final_op, view.get("api_spec", dict()))
        _check_operation_id(operation_ids, final_op, path, method)
        _fill_path_params(final_op, path)

        # We are required to have some response, so make one up.
        if not final_op["responses"]:
            final_op["responses"]["200"] = {
                "description": "",
            }
        spec.path(path, operations={method: final_op})

    json = spec.to_dict()
    return _perform_merges(json, merge, settings.get("openapi.merge"))


def _add_schemas(spec, registry, zone):
    for schema, name, schema_zone in registry.get("openapi.schemas", []):
        if zone is not None and zone != schema_zone:
            continue
        instance = ensure_schema(schema)
        if name is None:
            name = schema_name_resolver(instance)
        if not name:
            raise ValueError(
                f"Cannot determine a name for schema {schema!r}.  Pass `name` "
                "to `add_openapi_schema`."
            )
        spec.components.schema(name, schema=instance)


def _set_operation_id(op, method, view):
    operation_id = view.get("api_operation_id")
    if operation_id is None:
        return
    if isinstance(operation_id, dict):
        by_method = {k.lower(): v for k, v in operation_id.items()}
        if method in by_method:
            op["operationId"] = by_method[method]
        return
    methods = view["request_methods"] or ["GET"]
    if isinstance(methods, str):
        methods = [methods]
    if len(methods) > 1:
        raise ValueError(
            f"View {view['callable']!r} accepts multiple request methods, so "
            "`api_operation_id` must be a dict mapping each method to an "
            "operation ID."
        )
    op["operationId"] = operation_id


def _check_operation_id(operation_ids, op, path, method):
    operation_id = op.get("operationId")
    if operation_id is None:
        return
    endpoint = f"{method.upper()} {path}"
    if operation_id in operation_ids:
        raise ValueError(
            f"Duplicate operation ID {operation_id!r} for "
            f"{operation_ids[operation_id]} and {endpoint}."
        )
    operation_ids[operation_id] = endpoint


def _set_request_body(spec, op, view):
    op["requestBody"] = {
        "content": {
            "application/json": {
                "schema": ensure_schema(view["validate"]),
            },
        },
    }


def _set_query_params(spec, op, view):
    op["parameters"].append(
        {
            "in": "query",
            "schema": ensure_schema(view["validate"]),
        }
    )


def _set_response_body(spec, op, view):
    op["responses"]["200"] = {
        "description": "",
        "content": {
            "application/json": {
                "schema": ensure_schema(view["marshal"]),
            },
        },
    }


def _set_url_params(spec, op, view):
    context = view["context"]
    if not context:
        return
    params = getattr(context, "__params__", [])
    for param in params:
        param["in"] = "path"
        param["required"] = True
    op["parameters"].extend(params)


def _set_route_params(op, view, introspector, converter):
    route_name = view["route_name"]
    if not route_name:
        return
    route = introspector.get("routes", route_name)["object"]
    for predicate in route.predicates:
        if isinstance(predicate, ApiParamsPredicate):
            break
    else:
        return
    if isinstance(predicate.val, (list, tuple)):
        params = [dict(param) for param in predicate.val]
    else:
        params = converter.schema2parameters(
            ensure_schema(predicate.val), location="path"
        )
    for param in params:
        param["in"] = "path"
        param["required"] = True
    op["parameters"].extend(params)


def _fill_path_params(op, path):
    params = op.setdefault("parameters", [])
    declared = {
        param.get("name") for param in params if param.get("in") == "path"
    }
    for placeholder in PLACEHOLDER_RE.findall(path):
        name = _placeholder_name(placeholder)
        if name in declared:
            continue
        declared.add(name)
        params.append(
            {
                "name": name,
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            }
        )


def _set_tag(spec, op, view):
    context = view["context"]
    if not context:
        return
    tag = getattr(context, "__tag__", None)
    if not tag:
        return
    if isinstance(tag, dict):
        # Cheating and using the private variable spec._tags
        if not any(x["name"] == tag["name"] for x in spec._tags):
            spec.tag(tag)
        tag_name = tag["name"]
    else:
        tag_name = tag
    op.setdefault("tags", []).append(tag_name)


def _perform_merges(json, mergefile, merge_setting):
    # Perform merges
    if mergefile is None:
        merges = []
    elif isinstance(mergefile, str):
        merges = [mergefile]
    else:
        merges = list(mergefile)
    if not merge_setting:
        pass
    elif isinstance(merge_setting, str):
        merges.extend(x.strip() for x in merge_setting.split(","))
    else:
        merges.extend(merge_setting)
    for mergefile in merges:
        json = merge_spec(json, mergefile)
    return json


def merge_spec(spec, mergefile):
    """
    Load a YAML file and deep merge it into the spec.  ``mergefile`` may be a
    filesystem path or a package resource in the form ``package:path``.

    Nested dictionaries are merged recursively; any other values from the
    merge file, including lists, replace those in the spec.

    """
    if ":" in mergefile:
        module, _, path = mergefile.partition(":")
        fh = importlib.resources.files(module).joinpath(path).open()
    else:
        fh = open(mergefile)
    with fh:
        to_merge = yaml.safe_load(fh)
    return utils.deepupdate(spec, to_merge)


class ISpecGenerator(Interface):
    """
    Interface for a simple callable that returns the spec.

    """

    def __call__(zone, merge): ...


@implementer(ISpecGenerator)
class SpecGenerator:
    """
    Generate and cache specs for the given registry.

    :param registry:  The Pyramid application registry.
    :param create_spec:  The function used to generate each spec.  Defaults
        to :func:`create_spec`.

    """

    def __init__(self, registry, create_spec=create_spec):
        self.registry = registry
        self.create_spec = create_spec

    def __call__(self, zone, merge):
        if not merge:
            merge = ()
        elif isinstance(merge, str):
            merge = (merge,)
        return self._call(zone, tuple(merge))

    @functools.lru_cache
    def _call(self, zone, merge):
        return self.create_spec(self.registry, zone=zone, merge=merge)


def generate_html(spec):
    # Escape characters that could close the <script> tag or otherwise be
    # interpreted as HTML.  These can only appear inside JSON strings, where
    # the \\u escapes are equivalent.
    data = (
        json.dumps(spec, sort_keys=True)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return HTML_TEMPLATE.format(
        title=html.escape(spec["info"]["title"]),
        version=html.escape(spec["info"]["version"]),
        spec=data,
    )


HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
    <head>
        <title>{title} {version}</title>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link href="https://fonts.googleapis.com/css?family=Montserrat:300,400\
,700|Roboto:300,400,700" rel="stylesheet">
        <style>
            body {{
                margin: 0;
                padding: 0;
            }}
        </style>
    </head>
    <body>
        <div id="redoc"></div>
        <script type="text/json" id="spec">{spec}</script>
        <script type="module">
            import {{ init }} from "https://cdn.redoc.ly/redoc/v3.x/bundles/\
redoc.standalone.js";
            const el = document.getElementById("redoc");
            const spec = JSON.parse(document.getElementById("spec").text);
            init(spec, {{}}, el);
        </script>
    </body>
</html>
"""


def generate_yaml(spec):
    return yaml_utils.dict_to_yaml(spec)
