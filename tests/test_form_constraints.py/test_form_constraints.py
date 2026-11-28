"""Regression tests for Swagger 2 formData constraint carriage.

``Swagger2Operation._transform_form`` translates Swagger 2 formData
parameters into an OpenAPI 3 requestBody schema. The translation must
carry the JSON Schema validation keywords declared on a parameter
(``maximum``, ``maxLength``, ``enum``, ...) into the translated schema,
so the documented limits are enforced on the Swagger 2 formData path
like they are for query parameters, Swagger 2 body parameters and
OpenAPI 3 form bodies.
"""

from unittest import mock

from connexion import AsyncApp
from connexion.operations import Swagger2Operation


def echo(**kwargs):
    return {"dispatched": True, "got": {k: str(v) for k, v in sorted(kwargs.items())}}


def test_form_transformation_carries_validation_keywords():
    mock_self = mock.Mock()

    swagger_form_parameters = [
        {
            "in": "formData",
            "name": "int_param",
            "type": "integer",
            "maximum": 3,
            "exclusiveMaximum": False,
            "minimum": 0,
            "exclusiveMinimum": False,
            "multipleOf": 1,
        },
        {
            "in": "formData",
            "name": "string_param",
            "type": "string",
            "maxLength": 3,
            "minLength": 1,
            "pattern": "^[a-z]+$",
            "enum": ["a", "b"],
        },
        {
            "in": "formData",
            "name": "array_param",
            "type": "array",
            "items": {"type": "integer"},
            "collectionFormat": "csv",
            "maxItems": 5,
            "minItems": 1,
            "uniqueItems": True,
        },
    ]

    properties = Swagger2Operation._transform_form(
        mock_self, swagger_form_parameters
    )["schema"]["properties"]

    assert properties["int_param"] == {
        "type": "integer",
        "maximum": 3,
        "exclusiveMaximum": False,
        "minimum": 0,
        "exclusiveMinimum": False,
        "multipleOf": 1,
    }
    assert properties["string_param"] == {
        "type": "string",
        "maxLength": 3,
        "minLength": 1,
        "pattern": "^[a-z]+$",
        "enum": ["a", "b"],
    }
    assert properties["array_param"] == {
        "type": "array",
        "items": {"type": "integer"},
        "maxItems": 5,
        "minItems": 1,
        "uniqueItems": True,
    }


def test_form_transformation_carries_falsy_keyword_values():
    """Keyword values that are falsy (0, False) are declarations too and
    must be carried, not dropped as if absent."""
    mock_self = mock.Mock()

    swagger_form_parameters = [
        {
            "in": "formData",
            "name": "param",
            "type": "integer",
            "maximum": 0,
            "exclusiveMaximum": False,
            "minimum": 0,
            "exclusiveMinimum": False,
        }
    ]

    properties = Swagger2Operation._transform_form(
        mock_self, swagger_form_parameters
    )["schema"]["properties"]

    assert properties["param"] == {
        "type": "integer",
        "maximum": 0,
        "exclusiveMaximum": False,
        "minimum": 0,
        "exclusiveMinimum": False,
    }


def test_form_transformation_without_constraints_unchanged():
    """A parameter carrying no validation keywords transforms exactly as
    before: no keyword keys appear in the translated property."""
    mock_self = mock.Mock()

    swagger_form_parameters = [
        {
            "in": "formData",
            "name": "param",
            "type": "string",
            "default": "foo@bar.com",
            "required": True,
            "format": "email",
        }
    ]

    assert Swagger2Operation._transform_form(
        mock_self, swagger_form_parameters
    ) == {
        "schema": {
            "type": "object",
            "properties": {
                "param": {
                    "type": "string",
                    "format": "email",
                    "default": "foo@bar.com",
                }
            },
            "default": {"param": "foo@bar.com"},
            "required": ["param"],
        }
    }


SWAGGER2_SPEC = {
    "swagger": "2.0",
    "info": {"title": "form-constraints-sw2", "version": "1"},
    "paths": {
        "/form": {
            "post": {
                "operationId": f"{__name__}.echo",
                "consumes": ["application/x-www-form-urlencoded"],
                "parameters": [
                    {"name": "q", "in": "query", "type": "integer", "maximum": 3},
                    {
                        "name": "n",
                        "in": "formData",
                        "type": "integer",
                        "maximum": 3,
                    },
                    {
                        "name": "s",
                        "in": "formData",
                        "type": "string",
                        "maxLength": 3,
                    },
                    {
                        "name": "e",
                        "in": "formData",
                        "type": "string",
                        "enum": ["a", "b"],
                    },
                ],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}

# A separate API for the no-constraint control: within one API, two
# operations must not share an operationId.
SWAGGER2_FREE_SPEC = {
    "swagger": "2.0",
    "info": {"title": "form-constraints-sw2-free", "version": "1"},
    "paths": {
        "/free": {
            "post": {
                "operationId": f"{__name__}.echo",
                "consumes": ["application/x-www-form-urlencoded"],
                "parameters": [
                    {"name": "anything", "in": "formData", "type": "string"}
                ],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}

OPENAPI3_SPEC = {
    "openapi": "3.0.0",
    "info": {"title": "form-constraints-oa3", "version": "1"},
    "paths": {
        "/form": {
            "post": {
                "operationId": f"{__name__}.echo",
                "parameters": [
                    {
                        "name": "q",
                        "in": "query",
                        "schema": {"type": "integer", "maximum": 3},
                    }
                ],
                "requestBody": {
                    "content": {
                        "application/x-www-form-urlencoded": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "n": {"type": "integer", "maximum": 3},
                                    "s": {"type": "string", "maxLength": 3},
                                    "e": {"type": "string", "enum": ["a", "b"]},
                                },
                            }
                        }
                    }
                },
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}


def make_client(spec):
    app = AsyncApp(__name__)
    app.add_api(spec)
    return app.test_client()


def test_swagger2_form_constraints_are_enforced():
    with make_client(SWAGGER2_SPEC) as client:
        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "ab", "e": "a"}
        )
        assert response.status_code == 200

        # form maximum
        response = client.post(
            "/form", params={"q": "2"}, data={"n": "4", "s": "ab", "e": "a"}
        )
        assert response.status_code == 400

        # form maxLength
        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "abcd", "e": "a"}
        )
        assert response.status_code == 400

        # form enum
        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "ab", "e": "z"}
        )
        assert response.status_code == 400

        # query maximum control: enforced on the same operation
        response = client.post(
            "/form", params={"q": "4"}, data={"n": "2", "s": "ab", "e": "a"}
        )
        assert response.status_code == 400


def test_swagger2_form_without_constraints_accepts_any_value():
    """Control: a formData parameter with no declared constraints keeps
    accepting any value."""
    with make_client(SWAGGER2_FREE_SPEC) as client:
        response = client.post("/free", data={"anything": "a" * 100})
        assert response.status_code == 200


def test_openapi3_form_constraints_unchanged():
    """Control: the OpenAPI 3 form path does not pass through the Swagger 2
    transform and enforces the identical declarations, before and after."""
    with make_client(OPENAPI3_SPEC) as client:
        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "ab", "e": "a"}
        )
        assert response.status_code == 200

        response = client.post(
            "/form", params={"q": "2"}, data={"n": "4", "s": "ab", "e": "a"}
        )
        assert response.status_code == 400

        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "abcd", "e": "a"}
        )
        assert response.status_code == 400

        response = client.post(
            "/form", params={"q": "2"}, data={"n": "2", "s": "ab", "e": "z"}
        )
        assert response.status_code == 400
