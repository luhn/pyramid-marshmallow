from marshmallow import Schema, ValidationError, fields
from pyramid.response import Response
from pyramid.viewderivers import VIEW

__all__ = [
    "ValidationError",
]


def includeme(config):
    config.add_view_deriver(view_validator)
    config.add_view_deriver(view_marshaller, under="rendered_view", over=VIEW)
    config.add_view_deriver(view_api_spec)
    config.add_directive("add_openapi_schema", add_openapi_schema)
    config.add_route_predicate("api_params", ApiParamsPredicate)


class ApiParamsPredicate:
    """
    A route predicate for documenting a route's path parameters in the
    OpenAPI spec, as ``config.add_route(name, pattern, api_params=...)``.

    The value is a schema instance, schema class, or dictionary, as accepted
    by :func:`ensure_schema`, or a list of OpenAPI parameter objects.  It is
    only used to generate the spec and never affects route matching.

    """

    def __init__(self, val, config):
        if not isinstance(val, (list, tuple)):
            ensure_schema(val)
        self.val = val

    def text(self):
        return f"api_params = {self.val!r}"

    phash = text

    def __call__(self, info, request):
        return True


def add_openapi_schema(config, schema, name=None, zone=None):
    """
    Add a schema to the ``components.schemas`` section of the OpenAPI spec,
    even if it isn't attached to any view.

    :param schema:  A schema instance, schema class, or dictionary, as
        accepted by :func:`ensure_schema`.
    :param name:  The name of the schema in the spec.  Defaults to the
        schema's class name, stripped of any ``Schema`` suffix.  Required for
        schemas that cannot be named, such as those made from a dictionary.
    :param zone:  The schema's zone, as with ``api_zone`` on views.
    :raises ValueError:  If ``zone`` is ``False``.  Unlike views, a schema
        only exists to be in the spec, so to exclude one, don't add it.

    """
    if zone is False:
        raise ValueError(
            "`zone=False` is not supported by `add_openapi_schema`.  To "
            "exclude a schema from the spec, don't add it."
        )
    ensure_schema(schema)

    def register():
        config.registry.setdefault("openapi.schemas", []).append(
            (schema, name, zone)
        )

    config.action(None, register)


def make_schema(schema=None, **kwargs):
    """
    Create a schema from a dictionary.

    **Deprecated**:  Use `Schema.from_dict` instead.

    """
    return Schema.from_dict(schema or kwargs)


def ensure_schema(schema):
    """
    Handle a schema passed in as a view deriver.  Accepts a schema instance, a
    schema class (which is instantiated), or a dictionary (from which a nonce
    schema is created).

    """
    if schema is None:
        return None
    elif isinstance(schema, Schema):
        return schema
    elif isinstance(schema, type) and issubclass(schema, Schema):
        return schema()
    elif isinstance(schema, dict):
        return Schema.from_dict(schema)()
    else:
        raise TypeError("Schema is of invalid type.")


# Deprecated alias, use `ensure_schema` instead.
process_schema = ensure_schema


def view_validator(view, info):
    schema = ensure_schema(info.options.get("validate"))
    if schema is None:
        return view

    def wrapped(context, request):
        if request.method == "GET":
            data = dict()
            for k, v in request.GET.items():
                field = schema.fields.get(k)
                if isinstance(field, fields.List):
                    data.setdefault(k, []).append(v)
                else:
                    data[k] = v
        else:
            data = request.json_body
        request.data = schema.load(data)
        return view(context, request)

    return wrapped


view_validator.options = ("validate",)


def view_marshaller(view, info):
    schema = ensure_schema(info.options.get("marshal"))
    if schema is None:
        return view

    def wrapped(context, request):
        output = view(context, request)
        if isinstance(output, Response):
            return output
        else:
            return schema.dump(output)

    return wrapped


view_marshaller.options = ("marshal",)


def view_api_spec(view, info):
    return view


view_api_spec.options = ("api_spec", "api_zone", "api_operation_id")
