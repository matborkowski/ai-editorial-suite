"""Expose existing parsed test doubles through the SDK's deferred parse interface."""

import json
from types import SimpleNamespace

import httpx


def install_raw_response(responses):
    def dispatch(**options):
        result = responses.parse(**options)
        body = {
            "object": "response",
            "status": result.status,
            "usage": getattr(result, "usage", None),
        }
        return SimpleNamespace(
            http_response=httpx.Response(200, content=json.dumps(body, default=vars)),
            parse=lambda: result,
        )

    responses.with_raw_response = SimpleNamespace(parse=dispatch)
