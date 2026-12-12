import pytest
from connexion import AsyncApp, FlaskApp

SPEC = {
    "openapi": "3.0.0",
    "info": {"title": "trailing slash", "version": "1.0"},
    "paths": {
        "/test_endpoint": {
            "get": {
                "operationId": "test_strict_slashes.endpoint",
                "responses": {"200": {"description": "ok"}},
            },
            "post": {
                "operationId": "test_strict_slashes.endpoint_post",
                "responses": {"200": {"description": "ok"}},
            },
        },
        "/items/{item_id}": {
            "get": {
                "operationId": "test_strict_slashes.item",
                "parameters": [
                    {
                        "name": "item_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
                "responses": {"200": {"description": "ok"}},
            }
        },
        "/trailing/": {
            "get": {
                "operationId": "test_strict_slashes.trailing",
                "responses": {"200": {"description": "ok"}},
            }
        },
        "/reports": {
            "get": {
                "operationId": "test_strict_slashes.reports",
                "responses": {"200": {"description": "ok"}},
            }
        },
        "/reports/": {
            "get": {
                "operationId": "test_strict_slashes.reports_slash",
                "responses": {"200": {"description": "ok"}},
            }
        },
    },
}


def endpoint():
    return {"path": "test_endpoint"}


def endpoint_post():
    return {"path": "test_endpoint"}


def item(item_id):
    return {"item_id": item_id}


def trailing():
    return {"path": "trailing"}


def reports():
    return {"path": "reports"}


def reports_slash():
    return {"path": "reports/"}


def _app(app_class, **kwargs):
    app = app_class(__name__)
    app.add_api(SPEC, **kwargs)
    return app


@pytest.fixture(params=[FlaskApp, AsyncApp])
def slash_app_class(request):
    return request.param


def test_default_redirects_the_other_slash_form(slash_app_class):
    client = _app(slash_app_class).test_client()

    canonical = client.get("/test_endpoint", follow_redirects=False)
    assert canonical.status_code == 200
    assert canonical.json() == {"path": "test_endpoint"}

    redirected = client.get("/test_endpoint/", follow_redirects=False)
    assert redirected.status_code == 307
    assert redirected.headers["location"] == "http://testserver/test_endpoint"

    missing_slash = client.get("/trailing", follow_redirects=False)
    assert missing_slash.status_code == 307
    assert missing_slash.headers["location"] == "http://testserver/trailing/"


def test_strict_slashes_false_accepts_both_forms(slash_app_class):
    client = _app(slash_app_class, strict_slashes=False).test_client()

    for path in ("/test_endpoint", "/test_endpoint/"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200, path
        assert response.json() == {"path": "test_endpoint"}

    posted = client.post("/test_endpoint/", follow_redirects=False)
    assert posted.status_code == 200
    assert posted.json() == {"path": "test_endpoint"}

    for path in ("/trailing", "/trailing/"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200, path
        assert response.json() == {"path": "trailing"}


def test_strict_slashes_false_keeps_path_parameters(slash_app_class):
    client = _app(slash_app_class, strict_slashes=False).test_client()

    for path in ("/items/abc", "/items/abc/"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 200, path
        assert response.json() == {"item_id": "abc"}


def test_defined_slash_forms_keep_their_own_operation(slash_app_class):
    client = _app(slash_app_class, strict_slashes=False).test_client()

    plain = client.get("/reports", follow_redirects=False)
    assert plain.status_code == 200
    assert plain.json() == {"path": "reports"}

    slashed = client.get("/reports/", follow_redirects=False)
    assert slashed.status_code == 200
    assert slashed.json() == {"path": "reports/"}


def test_app_level_strict_slashes(slash_app_class):
    app = slash_app_class(__name__, strict_slashes=False)
    app.add_api(SPEC)
    client = app.test_client()

    response = client.get("/test_endpoint/", follow_redirects=False)
    assert response.status_code == 200
    assert response.json() == {"path": "test_endpoint"}


def test_query_string_is_kept_when_both_forms_match(slash_app_class):
    client = _app(slash_app_class, strict_slashes=False).test_client()

    response = client.get("/test_endpoint/?q=1", follow_redirects=False)
    assert response.status_code == 200
    assert response.json() == {"path": "test_endpoint"}
