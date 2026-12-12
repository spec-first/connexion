import subprocess
import sys
from textwrap import dedent
from unittest.mock import AsyncMock, Mock

import pytest
from connexion import AsyncApp
from connexion.json_schema import resolve_refs
from connexion.security import OAuthSecurityHandler


def test_import_and_local_api_without_http_clients(simple_api_spec_dir):
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent("""
                import sys
                sys.modules["requests"] = sys.modules["httpx"] = sys.modules["httpx2"] = None

                import connexion
                app = connexion.AsyncApp(__name__, specification_dir=sys.argv[1])
                app.add_api("openapi.yaml")
            """),
            str(simple_api_spec_dir),
        ],
        check=True,
    )


async def test_injected_http_clients(monkeypatch):
    monkeypatch.setitem(sys.modules, "requests", None)
    monkeypatch.setitem(sys.modules, "httpx", None)
    spec = {"$ref": "https://example.org/schema.yaml"}
    assert resolve_refs(spec, spec_fetch=lambda url: "type: object") == {
        "type": "object"
    }

    client = AsyncMock()
    client.get.return_value = Mock(status_code=200, json=lambda: {"sub": "alice"})
    handler = OAuthSecurityHandler(client=client)
    check = handler.get_token_info_remote("https://example.org/tokeninfo")
    assert await check("token") == {"sub": "alice"}


async def test_missing_http_client_extras(monkeypatch):
    for module in ("requests", "httpx", "httpx2"):
        monkeypatch.setitem(sys.modules, module, None)
    monkeypatch.delitem(sys.modules, "starlette.testclient", raising=False)

    app = AsyncApp(__name__)
    with pytest.raises(ImportError, match=r"connexion\[requests\]"):
        app.add_api("https://example.org/openapi.yaml")
    with pytest.raises(ImportError, match=r"connexion\[requests\]"):
        resolve_refs({"$ref": "https://example.org/schema.yaml"})
    with pytest.raises(ImportError, match=r"connexion\[httpx\]"):
        app.test_client()
    check = OAuthSecurityHandler().get_token_info_remote(
        "https://example.org/tokeninfo"
    )
    with pytest.raises(ImportError, match=r"connexion\[httpx\]"):
        await check("token")
