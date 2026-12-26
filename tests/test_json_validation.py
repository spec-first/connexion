import copy
import json
import pathlib

import pytest
from connexion import App
from connexion.json_schema import Draft4RequestValidator
from connexion.resolver import Resolver
from connexion.spec import Specification
from connexion.validators import (
    DefaultsJSONRequestBodyValidator,
    JSONRequestBodyValidator,
)
from jsonschema.validators import _utils, extend

from conftest import build_app_from_fixture


def test_validator_map(json_validation_spec_dir, spec):
    def validate_type(validator, types, instance, schema):
        types = _utils.ensure_list(types)
        errors = Draft4RequestValidator.VALIDATORS["type"](
            validator, types, instance, schema
        )
        yield from errors

        if "string" in types and "minLength" not in schema:
            errors = Draft4RequestValidator.VALIDATORS["minLength"](
                validator, 1, instance, schema
            )
            yield from errors

    MinLengthRequestValidator = extend(Draft4RequestValidator, {"type": validate_type})

    class MyJSONBodyValidator(JSONRequestBodyValidator):
        @property
        def _validator(self):
            return MinLengthRequestValidator(self._schema)

    validator_map = {"body": {"application/json": MyJSONBodyValidator}}

    app = App(__name__, specification_dir=json_validation_spec_dir)
    app.add_api(spec, validate_responses=True, validator_map=validator_map)
    app_client = app.test_client()

    res = app_client.post(
        "/v1.0/minlength",
        json={"foo": "bar"},
    )
    assert res.status_code == 200

    res = app_client.post(
        "/v1.0/minlength",
        json={"foo": ""},
    )
    assert res.status_code == 400


def test_readonly(json_validation_spec_dir, spec, app_class):
    app = build_app_from_fixture(
        json_validation_spec_dir,
        app_class=app_class,
        spec_file=spec,
        validate_responses=True,
    )
    app_client = app.test_client()

    res = app_client.get("/v1.0/user")
    assert res.status_code == 200
    assert res.json().get("user_id") == 7

    res = app_client.post(
        "/v1.0/user",
        json={"name": "max", "password": "1234"},
    )
    assert res.status_code == 200
    assert res.json().get("user_id") == 8

    res = app_client.post(
        "/v1.0/user",
        json={"user_id": 9, "name": "max"},
    )
    assert res.status_code == 200


def test_writeonly(json_validation_spec_dir, spec, app_class):
    app = build_app_from_fixture(
        json_validation_spec_dir,
        app_class=app_class,
        spec_file=spec,
        validate_responses=True,
    )
    app_client = app.test_client()

    res = app_client.post(
        "/v1.0/user",
        json={"name": "max", "password": "1234"},
    )
    assert res.status_code == 200
    assert "password" not in res.json()

    res = app_client.get("/v1.0/user")
    assert res.status_code == 200
    assert "password" not in res.json()

    res = app_client.get("/v1.0/user_with_password")
    assert res.status_code == 500
    assert res.json()["detail"].startswith(
        "Response body does not conform to specification"
    )


def test_nullable_default(json_validation_spec_dir, spec):
    spec_path = pathlib.Path(json_validation_spec_dir) / spec
    Specification.load(spec_path)


@pytest.mark.parametrize("spec", ["openapi.yaml"])
def test_multipart_form_json(json_validation_spec_dir, spec, app_class):
    app = build_app_from_fixture(
        json_validation_spec_dir,
        app_class=app_class,
        spec_file=spec,
        validate_responses=True,
    )
    app_client = app.test_client()

    res = app_client.post(
        "/v1.0/multipart_form_json",
        files={"file": b""},  # Force multipart/form-data content-type
        data={"x": json.dumps({"name": "joe", "age": 20})},
    )
    assert res.status_code == 200
    assert res.json()["name"] == "joe-reply"
    assert res.json()["age"] == 30


@pytest.mark.parametrize("spec", ["openapi.yaml"])
def test_multipart_form_json_array(json_validation_spec_dir, spec, app_class):
    app = build_app_from_fixture(
        json_validation_spec_dir,
        app_class=app_class,
        spec_file=spec,
        validate_responses=True,
    )
    app_client = app.test_client()

    res = app_client.post(
        "/v1.0/multipart_form_json_array",
        files={"file": b""},  # Force multipart/form-data content-type
        data={
            "x": json.dumps([{"name": "joe", "age": 20}, {"name": "alena", "age": 28}])
        },
    )
    assert res.status_code == 200
    assert res.json()[0]["name"] == "joe-reply"
    assert res.json()[0]["age"] == 30
    assert res.json()[1]["name"] == "alena-reply"
    assert res.json()[1]["age"] == 38


def test_defaults_body(json_validation_spec_dir, spec):
    """ensure that defaults applied that modify the body"""

    class MyDefaultsJSONBodyValidator(DefaultsJSONRequestBodyValidator):
        pass

    validator_map = {"body": {"application/json": MyDefaultsJSONBodyValidator}}

    app = App(__name__, specification_dir=json_validation_spec_dir)
    app.add_api(spec, validate_responses=True, validator_map=validator_map)
    app_client = app.test_client()

    res = app_client.post(
        "/v1.0/user",
        json={"name": "foo"},
    )
    assert res.status_code == 200
    assert res.json().get("human")


@pytest.mark.parametrize("payload", [[1, 2, 3], "hello", 42, True])
def test_defaults_body_non_object(app_class, payload):
    """Non-object JSON bodies should return 400 rather than raising AttributeError."""
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "test", "version": "1.0"},
        "paths": {
            "/items": {
                "post": {
                    "operationId": "echo_items",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "properties": {
                                        "name": {"type": "string", "default": "anon"},
                                    },
                                    "type": "object",
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/batch": {
                "post": {
                    "operationId": "echo_batch",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "array",
                                    "items": {
                                        "properties": {
                                            "active": {
                                                "type": "boolean",
                                                "default": True,
                                            },
                                        },
                                        "type": "object",
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            },
            "/untyped": {
                "post": {
                    "operationId": "echo_untyped",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "properties": {
                                        "name": {"type": "string", "default": "anon"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            },
        },
    }

    app = app_class(__name__)
    app.add_api(
        spec,
        resolver=Resolver(lambda _op_id: lambda body=None: {"body": body}),
        validator_map={"body": {"application/json": DefaultsJSONRequestBodyValidator}},
    )
    client = app.test_client()

    res = client.post("/items", json=payload)
    assert res.status_code == 400
    assert "is not of type 'object'" in res.json()["detail"]

    res_batch = client.post("/batch", json=[payload])
    assert res_batch.status_code == 400
    assert "is not of type 'object'" in res_batch.json()["detail"]

    res_untyped = client.post("/untyped", json=payload)
    assert res_untyped.status_code == 200
    assert res_untyped.json() == {"body": payload}


@pytest.mark.parametrize("spec_version", ["openapi3", "swagger2"])
def test_defaults_body_nested_nullable_object(app_class, spec_version):
    """Nested nullable object properties with inner defaults accept null without crashing."""
    if spec_version == "openapi3":
        spec = {
            "openapi": "3.0.0",
            "info": {"title": "test", "version": "1.0"},
            "paths": {
                "/user": {
                    "post": {
                        "operationId": "echo",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "name": {
                                                "type": "string",
                                                "default": "anon",
                                            },
                                            "profile": {
                                                "type": "object",
                                                "nullable": True,
                                                "properties": {
                                                    "role": {
                                                        "type": "string",
                                                        "default": "user",
                                                    },
                                                },
                                            },
                                        },
                                    }
                                }
                            },
                        },
                        "responses": {"200": {"description": "ok"}},
                    }
                }
            },
        }
    else:
        spec = {
            "swagger": "2.0",
            "info": {"title": "test", "version": "1.0"},
            "paths": {
                "/user": {
                    "post": {
                        "operationId": "echo",
                        "parameters": [
                            {
                                "name": "body",
                                "in": "body",
                                "required": True,
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "name": {
                                            "type": "string",
                                            "default": "anon",
                                        },
                                        "profile": {
                                            "type": "object",
                                            "x-nullable": True,
                                            "properties": {
                                                "role": {
                                                    "type": "string",
                                                    "default": "user",
                                                },
                                            },
                                        },
                                    },
                                },
                            }
                        ],
                        "responses": {"200": {"description": "ok"}},
                    }
                }
            },
        }

    app = app_class(__name__)
    app.add_api(
        spec,
        resolver=Resolver(lambda _op_id: lambda body=None: {"body": body}),
        validator_map={"body": {"application/json": DefaultsJSONRequestBodyValidator}},
    )
    client = app.test_client()

    res_null = client.post("/user", json={"profile": None})
    assert res_null.status_code == 200
    assert res_null.json() == {"body": {"name": "anon", "profile": None}}

    res_obj = client.post("/user", json={"profile": {}})
    assert res_obj.status_code == 200
    assert res_obj.json() == {"body": {"name": "anon", "profile": {"role": "user"}}}

    res_invalid = client.post("/user", json={"profile": "not-an-object"})
    assert res_invalid.status_code == 400
    assert "is not of type 'object'" in res_invalid.json()["detail"]


def test_defaults_body_does_not_mutate_schema_defaults():
    """Populating mutable defaults must not mutate the schema or share state across calls."""
    schema = {
        "type": "object",
        "properties": {
            "settings": {
                "type": "object",
                "default": {},
                "properties": {
                    "theme": {"type": "string", "default": "light"},
                },
            },
            "tags": {
                "type": "array",
                "default": ["initial"],
                "items": {"type": "string"},
            },
            "flag": {"type": "boolean", "default": True},
            "count": {"type": "integer", "default": 5},
        },
    }
    original_schema = copy.deepcopy(schema)
    validator = DefaultsJSONRequestBodyValidator(
        schema=schema,
        required=True,
        nullable=False,
        encoding="utf-8",
        strict_validation=False,
    )

    body1 = {}
    validator._validate(body1)
    assert body1 == {
        "settings": {"theme": "light"},
        "tags": ["initial"],
        "flag": True,
        "count": 5,
    }
    assert schema == original_schema

    body1["tags"].append("mutated")
    body1["settings"]["extra"] = True

    body2 = {"flag": False, "count": 0}
    validator._validate(body2)
    assert body2 == {
        "settings": {"theme": "light"},
        "tags": ["initial"],
        "flag": False,
        "count": 0,
    }
    assert schema == original_schema


@pytest.mark.parametrize(
    "chunks",
    [
        [{"type": "http.request", "body": b"null", "more_body": False}],
        [{"type": "http.request", "body": b"", "more_body": False}],
        [
            {"type": "http.request", "body": b"nu", "more_body": True},
            {"type": "http.request", "body": b"ll", "more_body": False},
        ],
    ],
)
async def test_mutable_validation_replays_messages_when_body_is_none(chunks):
    """wrap_receive with MUTABLE_VALIDATION=True replays consumed messages when body is None."""
    validator = DefaultsJSONRequestBodyValidator(
        schema={
            "type": "object",
            "nullable": True,
            "properties": {"name": {"type": "string", "default": "anon"}},
        },
        required=False,
        nullable=True,
        encoding="utf-8",
        strict_validation=False,
    )

    incoming = iter(chunks)

    async def receive():
        return next(incoming, {"type": "http.disconnect"})

    content_length = sum(len(chunk["body"]) for chunk in chunks)
    scope = {
        "type": "http",
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(content_length).encode()),
        ],
    }

    wrapped_receive, _ = await validator.wrap_receive(receive, scope=scope)

    replayed = []
    more_body = True
    while more_body:
        msg = await wrapped_receive()
        replayed.append(msg)
        more_body = msg.get("more_body", False)
        assert len(replayed) <= len(chunks)

    assert replayed == chunks


def test_defaults_body_nullable_null_and_empty_end_to_end(app_class):
    """Nullable JSON request bodies with null or empty payload complete cleanly with defaults validator."""
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "test", "version": "1.0"},
        "paths": {
            "/nullable": {
                "post": {
                    "operationId": "echo",
                    "requestBody": {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "nullable": True,
                                    "properties": {
                                        "name": {"type": "string", "default": "anon"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "ok"}},
                }
            }
        },
    }

    app = app_class(__name__)
    app.add_api(
        spec,
        resolver=Resolver(lambda _op_id: lambda body=None: {"body": body}),
        validator_map={"body": {"application/json": DefaultsJSONRequestBodyValidator}},
    )
    client = app.test_client()

    res_null = client.post(
        "/nullable",
        content="null",
        headers={"Content-Type": "application/json"},
    )
    assert res_null.status_code == 200
    assert res_null.json() == {"body": None}

    res_empty = client.post(
        "/nullable",
        content="",
        headers={"Content-Type": "application/json"},
    )
    assert res_empty.status_code == 200
    assert res_empty.json() == {"body": None}

    res_obj = client.post("/nullable", json={})
    assert res_obj.status_code == 200
    assert res_obj.json() == {"body": {"name": "anon"}}
