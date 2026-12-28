import typing as t
from unittest.mock import Mock

import pytest
from connexion import FlaskApp
from connexion.middleware import ConnexionMiddleware, MiddlewarePosition
from connexion.middleware.server_error import ServerErrorMiddleware
from connexion.middleware.swagger_ui import SwaggerUIMiddleware
from connexion.spec import Specification
from connexion.types import Environ, ResponseStream, StartResponse, WSGIApp
from starlette.datastructures import MutableHeaders
from starlette.testclient import TestClient

from conftest import build_app_from_fixture


class TestMiddleware:
    """Middleware to check if operation is accessible on scope."""

    __test__ = False

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        operation_id = scope["extensions"]["connexion_routing"]["operation_id"]

        async def patched_send(message):
            if message["type"] != "http.response.start":
                await send(message)
                return

            message.setdefault("headers", [])
            headers = MutableHeaders(scope=message)
            headers["operation_id"] = operation_id

            await send(message)

        await self.app(scope, receive, patched_send)


@pytest.fixture(scope="session")
def middleware_app(spec, app_class):
    middlewares = ConnexionMiddleware.default_middlewares + [TestMiddleware]
    return build_app_from_fixture(
        "simple", app_class=app_class, spec_file=spec, middlewares=middlewares
    )


def test_routing_middleware(middleware_app):
    app_client = middleware_app.test_client()

    response = app_client.post("/v1.0/greeting/robbe")

    assert response.headers.get("operation_id") == "fakeapi.hello.post_greeting", (
        response.status_code
    )


@pytest.mark.parametrize("static_first", [False, True])
def test_routing_prefers_static_paths(
    simple_api_spec_dir, spec, app_class, static_first
):
    specification = Specification.load(simple_api_spec_dir / spec).raw
    paths = {
        "/bye/{name}": specification["paths"]["/bye/{name}"],
        "/bye/me": {
            "head": {
                "operationId": "fakeapi.hello.get",
                "responses": {"200": {"description": "The current user headers"}},
            },
            "get": {
                "operationId": "fakeapi.hello.api_list",
                "responses": {"200": {"description": "The current user"}},
            },
        },
    }
    specification["paths"] = (
        dict(reversed(list(paths.items()))) if static_first else paths
    )
    app = app_class(__name__)
    app.add_api(specification)
    app.add_middleware(TestMiddleware)
    client = app.test_client()

    response = client.get("/v1.0/bye/me")
    assert response.status_code == 200
    assert response.headers["operation_id"] == "fakeapi.hello.api_list"
    assert response.json() == "a"

    response = client.head("/v1.0/bye/me")
    assert response.status_code == 200
    assert response.headers["operation_id"] == "fakeapi.hello.get"

    response = client.get("/v1.0/bye/Ada")
    assert response.status_code == 200
    assert response.headers["operation_id"] == "fakeapi.hello.get_bye"
    assert response.text == "Goodbye Ada"


def test_add_middleware(spec, app_class):
    """Test adding middleware via the `add_middleware` method."""
    app = build_app_from_fixture("simple", app_class=app_class, spec_file=spec)
    app.add_middleware(TestMiddleware)

    app_client = app.test_client()
    response = app_client.post("/v1.0/greeting/robbe")

    assert response.headers.get("operation_id") == "fakeapi.hello.post_greeting", (
        response.status_code
    )


def test_position(spec, app_class):
    """Test adding middleware via the `add_middleware` method."""
    middlewares = [
        middleware
        for middleware in ConnexionMiddleware.default_middlewares
        if middleware != SwaggerUIMiddleware
    ]
    app = build_app_from_fixture(
        "simple", app_class=app_class, spec_file=spec, middlewares=middlewares
    )

    with pytest.raises(ValueError) as exc_info:
        app.add_middleware(TestMiddleware, position=MiddlewarePosition.BEFORE_SWAGGER)

    assert (
        exc_info.value.args[0]
        == f"Could not insert middleware at position BEFORE_SWAGGER. "
        f"Please make sure you have a {SwaggerUIMiddleware} in your stack."
    )


def test_add_wsgi_middleware(spec):
    app: FlaskApp = build_app_from_fixture("simple", app_class=FlaskApp, spec_file=spec)

    class WSGIMiddleware:
        def __init__(self, app_: WSGIApp, mock_counter):
            self.next_app = app_
            self.mock_counter = mock_counter

        def __call__(
            self, environ: Environ, start_response: StartResponse
        ) -> ResponseStream:
            self.mock_counter()
            return self.next_app(environ, start_response)

    mock = Mock()
    app.add_wsgi_middleware(WSGIMiddleware, mock_counter=mock)

    app_client = app.test_client()
    app_client.post("/v1.0/greeting/robbe")

    mock.assert_called_once()


def test_server_error_middleware():
    """Test that ServerErrorMiddleware returns an RFC 7807 problem response for unhandled exceptions."""

    async def broken_app(scope, receive, send):
        raise RuntimeError("Unexpected failure")

    middleware = ServerErrorMiddleware(broken_app)

    client_handling = TestClient(middleware, raise_server_exceptions=False)
    response = client_handling.get("/")
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    data = response.json()
    assert data["title"] == "Internal Server Error"
    assert data["status"] == 500

    client_raising = TestClient(middleware, raise_server_exceptions=True)
    with pytest.raises(RuntimeError, match="Unexpected failure"):
        client_raising.get("/")


def test_server_error_middleware_in_app(app_class):
    """Test that an exception raised outside the ExceptionMiddleware is handled by the
    ServerErrorMiddleware in the default middleware stack."""

    class RaisingMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                raise RuntimeError("Unexpected failure")
            await self.app(scope, receive, send)

    app = app_class(__name__)
    app.add_middleware(RaisingMiddleware, position=MiddlewarePosition.BEFORE_EXCEPTION)

    app_client = app.test_client(raise_server_exceptions=False)
    response = app_client.get("/")
    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Internal Server Error"
