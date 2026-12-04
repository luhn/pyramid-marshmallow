from .spec import ISpecGenerator, SpecGenerator
from .views import (
    add_openapi_html_view,
    add_openapi_json_view,
    add_openapi_yaml_view,
)


def includeme(config):
    config.include("pyramid_marshmallow")
    config.registry.registerUtility(
        SpecGenerator(config.registry),
        ISpecGenerator,
    )
    config.add_directive("add_openapi_json_view", add_openapi_json_view)
    config.add_directive("add_openapi_html_view", add_openapi_html_view)
    config.add_directive("add_openapi_yaml_view", add_openapi_yaml_view)
