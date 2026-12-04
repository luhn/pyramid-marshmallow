import functools
import json

from pyramid.response import Response

from .spec import ISpecGenerator, generate_html, generate_yaml


def _inject_params(view, zone=None, merge=None):
    """
    Add `zone` and `merge` arguments to given view callable.

    This is a plain function rather than `functools.partial`.  Pyramid
    inspects the view's signature to decide whether to call it with
    `(request)` or `(context, request)`, and on PyPy it can't see through a
    partial, so it would pass the context as `request` and the request as
    `zone`.

    """

    @functools.wraps(view)
    def wrapper(request):
        return view(request, zone=zone, merge=merge)

    return wrapper


def add_openapi_json_view(config, *, zone=None, merge=None, **kwargs):
    """
    Add a view that returns the JSON spec with the given zone and mergefiles.
    Additional keyword args are passed to `Configuration.add_view`.  The view
    is excluded from the spec unless `api_zone` is given.

    """
    kwargs.setdefault("api_zone", False)
    config.add_view(
        _inject_params(json_view, zone=zone, merge=merge),
        **kwargs,
    )


def json_view(request, zone=None, merge=None):
    generator = request.registry.getUtility(ISpecGenerator)
    indent = 2 if "pretty" in request.GET else None
    body = json.dumps(generator(zone, merge), indent=indent)
    return Response(
        body=body,
        content_type="application/json",
        charset="utf-8",
    )


def add_openapi_html_view(config, *, zone=None, merge=None, **kwargs):
    """
    Add a view that returns a redoc page for a spec with the given zone and
    mergefiles.  Additional keyword args are passed to
    `Configuration.add_view`.  The view is excluded from the spec unless
    `api_zone` is given.

    """
    kwargs.setdefault("api_zone", False)
    config.add_view(
        _inject_params(html_view, zone=zone, merge=merge),
        **kwargs,
    )


def html_view(request, zone=None, merge=None):
    generator = request.registry.getUtility(ISpecGenerator)
    body = generate_html(generator(zone, merge))
    return Response(
        body=body,
        content_type="text/html",
    )


def add_openapi_yaml_view(config, *, zone=None, merge=None, **kwargs):
    """
    Add a view that returns a YAML spec with the given zone and mergefiles.
    Additional keyword args are passed to `Configuration.add_view`.  The view
    is excluded from the spec unless `api_zone` is given.

    """
    kwargs.setdefault("api_zone", False)
    config.add_view(
        _inject_params(yaml_view, zone=zone, merge=merge),
        **kwargs,
    )


def yaml_view(request, zone=None, merge=None):
    generator = request.registry.getUtility(ISpecGenerator)
    body = generate_yaml(generator(zone, merge))
    return Response(
        body=body,
        content_type="text/yaml",
    )
