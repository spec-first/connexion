from connexion import AsyncApp
from connexion.resolver import Resolver


def test_async_app_streams_an_async_generator():
    async def stream():
        yield b"first\n"
        yield b"second\n"

    async def handler():
        return stream()

    app = AsyncApp(__name__)
    app.add_api(
        {
            "openapi": "3.0.3",
            "info": {"title": "Streaming", "version": "1.0"},
            "paths": {
                "/stream": {
                    "get": {
                        "operationId": "stream",
                        "responses": {
                            "200": {
                                "description": "Stream",
                                "content": {
                                    "application/octet-stream": {
                                        "schema": {"type": "string", "format": "binary"}
                                    },
                                    "application/json": {"schema": {"type": "object"}},
                                },
                            }
                        },
                    }
                }
            },
        },
        resolver=Resolver(function_resolver=lambda _: handler),
    )

    response = app.test_client().get("/stream")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.content == b"first\nsecond\n"
