"""
This module defines URIParsers which parse query and path parameters according to OpenAPI
serialization rules.
"""

import abc
import json
import logging
import re

from connexion.exceptions import TypeValidationError
from connexion.utils import all_json, coerce_type, deep_merge

logger = logging.getLogger("connexion.decorators.uri_parsing")

QUERY_STRING_DELIMITERS = {
    "spaceDelimited": " ",
    "pipeDelimited": "|",
    "simple": ",",
    "form": ",",
}


def _get_header_values(headers, name):
    """All values of a header, matched case-insensitively."""
    if hasattr(headers, "getlist"):  # Starlette and Werkzeug headers
        return headers.getlist(name)
    return [v for k, v in headers.items() if k.lower() == name.lower()]


class AbstractURIParser(metaclass=abc.ABCMeta):
    parsable_parameters = ["query", "path"]

    def __init__(self, param_defns, body_defn):
        """
        a URI parser is initialized with parameter definitions.
        When called with a request object, it handles array types in the URI
        both in the path and query according to the spec.
        Some examples include:
        - https://mysite.fake/in/path/1,2,3/            # path parameters
        - https://mysite.fake/?in_query=a,b,c           # simple query params
        - https://mysite.fake/?in_query=a|b|c           # various separators
        - https://mysite.fake/?in_query=a&in_query=b,c  # complex query params
        """
        self._param_defns = {
            p["name"]: p for p in param_defns if p["in"] in self.parsable_parameters
        }
        # Header names are case-insensitive and may clash with query parameter names
        self._header_defns = [p for p in param_defns if p["in"] == "header"]
        self._body_schema = body_defn.get("schema", {})
        self._body_encoding = body_defn.get("encoding", {})

    @property
    @abc.abstractmethod
    def param_defns(self):
        """
        returns the parameter definitions by name
        """

    @property
    @abc.abstractmethod
    def param_schemas(self):
        """
        returns the parameter schemas by name
        """

    def __repr__(self):
        """
        :rtype: str
        """
        return "<{classname}>".format(
            classname=self.__class__.__name__
        )  # pragma: no cover

    @abc.abstractmethod
    def resolve_form(self, form_data):
        """Resolve cases where form parameters are provided multiple times."""

    @abc.abstractmethod
    def resolve_query(self, query_data):
        """Resolve cases where query parameters are provided multiple times."""

    @abc.abstractmethod
    def resolve_path(self, path):
        """Resolve cases where path parameters include lists"""

    @abc.abstractmethod
    def _resolve_param_duplicates(self, values, param_defn, _in):
        """Resolve cases where query parameters are provided multiple times.
        For example, if the query string is '?a=1,2,3&a=4,5,6' the value of
        `a` could be "4,5,6", or "1,2,3" or "1,2,3,4,5,6" depending on the
        implementation.
        """

    @abc.abstractmethod
    def _split(self, value, param_defn, _in):
        """
        takes a string, a parameter definition, and a parameter type
        and returns an array that has been constructed according to
        the parameter definition.
        """

    def _deserialize_object(self, value, param_defn, _in):
        """Deserialize a serialized object parameter into a dict.

        The default implementation leaves the value untouched.
        """
        return value

    def _deserialize_header(self, value, param_defn):
        """Deserialize a header value according to the parameter definition.

        The default implementation leaves the value untouched.
        """
        return value

    def resolve_headers(self, headers):
        """
        takes the request headers and returns the values of the header parameters
        defined in the spec, deserialized and coerced to their schema types. Header
        names are matched case-insensitively and returned as defined in the spec.
        Headers that are not defined as parameters are not included.

        For an array header, repeated header lines are combined, as they are
        equivalent to a single comma-separated line. Otherwise the first line is
        used, like ``headers.get()``.
        """
        resolved = {}
        for param_defn in self._header_defns:
            name = param_defn["name"]
            values = _get_header_values(headers, name)
            if not values:
                continue
            schema = param_defn.get("schema", param_defn)
            if schema.get("type") == "array":
                value = [
                    item
                    for v in values
                    for item in self._split(v, param_defn, "header")
                ]
            else:
                value = self._deserialize_header(values[0], param_defn)
            try:
                # "parameter": the array is already split according to its style
                value = coerce_type(param_defn, value, "parameter", name)
            except TypeValidationError:
                pass
            resolved[name] = value
        return resolved

    def resolve_params(self, params, _in):
        """
        takes a dict of parameters, and resolves the values into
        the correct array type handling duplicate values, and splitting
        based on the collectionFormat defined in the spec. Serialized
        objects are deserialized by ``_deserialize_object``.
        """
        resolved_param = {}
        for k, values in params.items():
            param_defn = self.param_defns.get(k)
            param_schema = self.param_schemas.get(k)

            if not (param_defn or param_schema):
                # rely on validation
                resolved_param[k] = values
                continue

            if _in == "path":
                # multiple values in a path is impossible
                values = [values]

            if param_schema and param_schema["type"] == "array":
                # resolve variable re-assignment, handle explode
                values = self._resolve_param_duplicates(values, param_defn, _in)
                # handle array styles
                resolved_param[k] = self._split(values, param_defn, _in)
            elif param_schema and param_schema.get("type") == "object":
                resolved_param[k] = self._deserialize_object(
                    values[-1], param_defn, _in
                )
            else:
                resolved_param[k] = values[-1]

            try:
                resolved_param[k] = coerce_type(
                    param_defn, resolved_param[k], "parameter", k
                )
            except TypeValidationError:
                pass

        return resolved_param


class OpenAPIURIParser(AbstractURIParser):
    style_defaults = {
        "path": "simple",
        "header": "simple",
        "query": "form",
        "cookie": "form",
        "form": "form",
    }

    @property
    def param_defns(self):
        return self._param_defns

    @property
    def form_defns(self):
        return {k: v for k, v in self._body_schema.get("properties", {}).items()}

    @property
    def param_schemas(self):
        return {k: v.get("schema", {}) for k, v in self.param_defns.items()}

    def resolve_form(self, form_data):
        if self._body_schema is None or self._body_schema.get("type") != "object":
            return form_data
        for k in form_data:
            encoding = self._body_encoding.get(k, {"style": "form"})
            defn = self.form_defns.get(k, {})
            # TODO support more form encoding styles
            form_data[k] = self._resolve_param_duplicates(
                form_data[k], encoding, "form"
            )
            if "contentType" in encoding and all_json([encoding.get("contentType")]):
                form_data[k] = json.loads(form_data[k])
            elif defn and defn["type"] == "array":
                form_data[k] = self._split(form_data[k], encoding, "form")
            form_data[k] = coerce_type(defn, form_data[k], "requestBody", k)
        return form_data

    def _make_deep_object(self, k, v):
        """consumes keys, value pairs like (a[foo][bar], "baz")
        returns (a, {"foo": {"bar": "baz"}}}, is_deep_object)
        """
        root_key = None
        if k in self.param_schemas.keys():
            return k, v, False
        else:
            for key in self.param_schemas.keys():
                # A bracketed key belongs to a parameter only when it starts
                # with `<name>[`. The longest matching parameter name wins, so
                # that `abc[foo]` is attributed to `abc` and not to `a`.
                if k.startswith(key + "[") and (
                    root_key is None or len(key) > len(root_key)
                ):
                    root_key = key

        if not root_key:
            root_key = k.split("[", 1)[0]
            if k == root_key:
                return k, v, False

        if not self._is_deep_object_style_param(root_key):
            return k, v, False

        key_path = re.findall(r"\[([^\[\]]*)\]", k)
        root = prev = node = {}
        for k in key_path:
            node[k] = {}
            prev = node
            node = node[k]
        prev[k] = v[0]
        return root_key, [root], True

    def _is_deep_object_style_param(self, param_name):
        default_style = self.style_defaults["query"]
        style = self.param_defns.get(param_name, {}).get("style", default_style)
        return style == "deepObject"

    def _preprocess_deep_objects(self, query_data):
        """deep objects provide a way of rendering nested objects using query
        parameters.
        """
        deep = [self._make_deep_object(k, v) for k, v in query_data.items()]
        root_keys = [k for k, v, is_deep_object in deep]
        ret = dict.fromkeys(root_keys, [{}])
        for k, v, is_deep_object in deep:
            if is_deep_object:
                ret[k] = [deep_merge(v[0], ret[k][0])]
            else:
                ret[k] = v
        return ret

    @staticmethod
    def _parse_object(value, explode):
        """Parse an object serialized as ``k1,v1,k2,v2`` (``explode=False``) or
        ``k1=v1,k2=v2`` (``explode=True``). Malformed values are returned unchanged
        so that validation rejects them.
        """
        parts = value.split(",") if value else []
        if explode:
            if any("=" not in part for part in parts):
                return value
            return dict(part.split("=", 1) for part in parts)
        if len(parts) % 2:
            return value
        return dict(zip(parts[::2], parts[1::2]))

    def _deserialize_object(self, value, param_defn, _in):
        """Deserialize a ``style: form``, ``explode: false`` object query parameter
        (``?param=k1,v1,k2,v2``). Other styles are left untouched.
        """
        if not isinstance(value, str) or _in != "query":
            return value
        style = param_defn.get("style", self.style_defaults[_in])
        if style != "form" or param_defn.get("explode", True):
            return value
        return self._parse_object(value, explode=False)

    def _deserialize_header(self, value, param_defn):
        """Deserialize a ``style: simple`` object header (``k1,v1,k2,v2`` or, with
        ``explode: true``, ``k1=v1,k2=v2``). Arrays are split in ``resolve_headers``.
        """
        if param_defn.get("schema", {}).get("type") != "object":
            return value
        return self._parse_object(value, param_defn.get("explode", False))

    def _preprocess_form_objects(self, query_data):
        """An object with ``style: form`` and ``explode: true`` (the default for query
        parameters) is serialized as one query parameter per property
        (``?name=a&size=3``). Collect the keys of its declared ``properties`` into the
        object parameter, and drop the ones that are not query parameters themselves.
        Keys that would only match ``additionalProperties`` are not collected, as they
        cannot be told apart from unknown parameters.
        """
        original = query_data
        query_data = dict(query_data)
        consumed = set()
        for name, param_defn in self.param_defns.items():
            schema = param_defn.get("schema", {})
            if (
                param_defn.get("in") != "query"
                or schema.get("type") != "object"
                or param_defn.get("style", "form") != "form"
                or not param_defn.get("explode", True)
            ):
                continue
            properties = schema.get("properties", {})
            obj = {key: original[key][-1] for key in properties if key in original}
            if obj:
                query_data[name] = [obj]
                consumed.update(obj)
        declared_query = {
            name for name, defn in self.param_defns.items() if defn.get("in") == "query"
        }
        for key in consumed - declared_query:
            query_data.pop(key, None)
        return query_data

    def resolve_query(self, query_data):
        query_data = self._preprocess_form_objects(query_data)
        query_data = self._preprocess_deep_objects(query_data)
        return self.resolve_params(query_data, "query")

    def resolve_path(self, path_data):
        return self.resolve_params(path_data, "path")

    @staticmethod
    def _resolve_param_duplicates(values, param_defn, _in):
        """Resolve cases where query parameters are provided multiple times.
        The default behavior is to use the first-defined value.
        For example, if the query string is '?a=1,2,3&a=4,5,6' the value of
        `a` would be "4,5,6".
        However, if 'explode' is 'True' then the duplicate values
        are concatenated together and `a` would be "1,2,3,4,5,6".
        """
        default_style = OpenAPIURIParser.style_defaults[_in]
        style = param_defn.get("style", default_style)
        delimiter = QUERY_STRING_DELIMITERS.get(style, ",")
        is_form = style == "form"
        explode = param_defn.get("explode", is_form)
        if explode:
            return delimiter.join(values)

        # default to last defined value
        return values[-1]

    @staticmethod
    def _split(value, param_defn, _in):
        default_style = OpenAPIURIParser.style_defaults[_in]
        style = param_defn.get("style", default_style)
        delimiter = QUERY_STRING_DELIMITERS.get(style, ",")
        return value.split(delimiter)


class Swagger2URIParser(AbstractURIParser):
    """
    Adheres to the Swagger2 spec,
    Assumes that the last defined query parameter should be used.
    """

    parsable_parameters = ["query", "path", "formData"]

    @property
    def param_defns(self):
        return self._param_defns

    @property
    def param_schemas(self):
        return self._param_defns  # swagger2 conflates defn and schema

    def resolve_form(self, form_data):
        return self.resolve_params(form_data, "form")

    def resolve_query(self, query_data):
        return self.resolve_params(query_data, "query")

    def resolve_path(self, path_data):
        return self.resolve_params(path_data, "path")

    @staticmethod
    def _resolve_param_duplicates(values, param_defn, _in):
        """Resolve cases where query parameters are provided multiple times.
        The default behavior is to use the first-defined value.
        For example, if the query string is '?a=1,2,3&a=4,5,6' the value of
        `a` would be "4,5,6".
        However, if 'collectionFormat' is 'multi' then the duplicate values
        are concatenated together and `a` would be "1,2,3,4,5,6".
        """
        if param_defn.get("collectionFormat") == "multi":
            return ",".join(values)
        # default to last defined value
        return values[-1]

    @staticmethod
    def _split(value, param_defn, _in):
        if param_defn.get("collectionFormat") == "pipes":
            return value.split("|")
        return value.split(",")


class FirstValueURIParser(Swagger2URIParser):
    """
    Adheres to the Swagger2 spec
    Assumes that the first defined query parameter should be used
    """

    @staticmethod
    def _resolve_param_duplicates(values, param_defn, _in):
        """Resolve cases where query parameters are provided multiple times.
        The default behavior is to use the first-defined value.
        For example, if the query string is '?a=1,2,3&a=4,5,6' the value of
        `a` would be "1,2,3".
        However, if 'collectionFormat' is 'multi' then the duplicate values
        are concatenated together and `a` would be "1,2,3,4,5,6".
        """
        if param_defn.get("collectionFormat") == "multi":
            return ",".join(values)
        # default to first defined value
        return values[0]


class AlwaysMultiURIParser(Swagger2URIParser):
    """
    Does not adhere to the Swagger2 spec, but is backwards compatible with
    connexion behavior in version 1.4.2
    """

    @staticmethod
    def _resolve_param_duplicates(values, param_defn, _in):
        """Resolve cases where query parameters are provided multiple times.
        The default behavior is to join all provided parameters together.
        For example, if the query string is '?a=1,2,3&a=4,5,6' the value of
        `a` would be "1,2,3,4,5,6".
        """
        if param_defn.get("collectionFormat") == "pipes":
            return "|".join(values)
        return ",".join(values)
