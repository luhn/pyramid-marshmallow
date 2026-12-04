from pyramid.config import Configurator

DEFAULT_SETTINGS = {
    "openapi.title": "Widgets",
    "openapi.version": "1.0.0",
    "openapi.openapi_version": "3.0.2",
}


def main(global_config, **settings):
    config = Configurator(settings={**DEFAULT_SETTINGS, **settings})
    config.include("pyramid_marshmallow")
    config.add_route("widgets", "/widgets")
    config.add_view(list_widgets, route_name="widgets", api_zone="public")
    config.add_route("widget", "/widgets/{id}")
    config.add_view(
        delete_widget,
        route_name="widget",
        request_method="DELETE",
        api_zone="admin",
    )
    return config.make_wsgi_app()


def make_app():
    return main({})


def list_widgets(request):
    """List widgets."""


def delete_widget(request):
    """Delete a widget."""


app = make_app()
