from datetime import date as Date

from marshmallow import Schema, fields
from pyramid.httpexceptions import HTTPCreated


def includeme(config):
    config.include("pyramid_marshmallow")

    # Path parameters from a schema class, with a regex placeholder.
    config.add_route(
        "album",
        r"/album/{albumId:\d+}",
        api_params=AlbumParamsSchema,
    )
    config.add_view(
        view,
        route_name="album",
        request_method="GET",
        marshal=AlbumSchema(),
        renderer="json",
    )
    config.add_view(
        update,
        route_name="album",
        request_method="POST",
        validate=AlbumSchema(),
        marshal=AlbumSchema(),
        renderer="json",
    )

    # Path parameters from a dictionary of fields.
    config.add_route(
        "track",
        "/album/{albumId}/track/{trackNumber}",
        api_params={
            "albumId": fields.Integer(
                metadata={"description": "The ID of the album."},
            ),
            "trackNumber": fields.Integer(
                metadata={"description": "The track's position."},
            ),
        },
    )
    config.add_view(track, route_name="track", renderer="json")

    # Path parameters from a list of parameter objects.
    config.add_route(
        "artist",
        "/artist/{artistId}",
        api_params=[
            {
                "name": "artistId",
                "description": "The artist's slug.",
                "schema": {"type": "string", "pattern": "^[a-z-]+$"},
            },
        ],
    )
    config.add_view(artist, route_name="artist", renderer="json")

    # No path parameters declared.
    config.add_route("like", "/album/{albumId}/like")
    config.add_view(
        like,
        route_name="like",
        request_method="POST",
        renderer="json",
    )

    return config


class AlbumParamsSchema(Schema):
    album_id = fields.Integer(
        data_key="albumId",
        metadata={"description": "The ID of the album."},
    )


class AlbumSchema(Schema):
    """
    Information about an album.

    """

    id = fields.Integer(dump_only=True)
    title = fields.String()
    release_date = fields.Date(allow_none=True)


def view(request):
    """
    Get an album.

    """
    return {
        "id": int(request.matchdict["albumId"]),
        "title": "Hunky Dory",
        "release_date": Date(1971, 12, 17),
    }


def update(request):
    """
    Update an album.

    """
    return dict(request.data, id=int(request.matchdict["albumId"]))


def track(request):
    """
    Get a track on an album.

    """
    return {
        "album": int(request.matchdict["albumId"]),
        "track": int(request.matchdict["trackNumber"]),
    }


def artist(request):
    """
    Get an artist.

    """
    return {"artist": request.matchdict["artistId"]}


def like(request):
    """
    Indicate that you like an album.

    ---
    responses:
        201:
            description: |
                Indicates that the like was successfully recorded.

    """
    return HTTPCreated()
