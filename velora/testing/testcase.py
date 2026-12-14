"""Testing harness powered by FastAPI's TestClient."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


class TestResponse:
    def __init__(self, raw_response: Any) -> None:
        self.raw = raw_response

    def status(self) -> int: return self.raw.status_code
    def content(self) -> str: return self.raw.text

    def json(self, path_key: str | None = None) -> Any:
        data = self.raw.json()
        if path_key is None:
            return data
        curr = data
        for seg in path_key.split("."):
            if isinstance(curr, dict):
                curr = curr.get(seg)
            elif isinstance(curr, list) and seg.isdigit():
                curr = curr[int(seg)]
            else:
                return None
        return curr

    def assert_status(self, expected: int) -> TestResponse:
        assert self.status() == expected, f"Expected {expected}, got {self.status()}. Body: {self.content()}"
        return self

    def assert_ok(self) -> TestResponse: return self.assert_status(200)
    def assert_created(self) -> TestResponse: return self.assert_status(201)
    def assert_no_content(self) -> TestResponse: return self.assert_status(204)
    def assert_unauthorized(self) -> TestResponse: return self.assert_status(401)
    def assert_forbidden(self) -> TestResponse: return self.assert_status(403)
    def assert_not_found(self) -> TestResponse: return self.assert_status(404)
    def assert_unprocessable(self) -> TestResponse: return self.assert_status(422)

    def assert_see(self, text: str) -> TestResponse:
        assert text in self.content(), f"Did not find [{text}] in body."
        return self

    def assert_json(self, subset: dict[str, Any]) -> TestResponse:
        actual = self.json()

        def check(target: Any, sub: dict[str, Any]) -> None:
            for k, v in sub.items():
                if isinstance(v, dict):
                    assert isinstance(target.get(k), dict), f"Missing nested key [{k}]"
                    check(target[k], v)
                else:
                    assert target.get(k) == v, f"Key [{k}] mismatch: {target.get(k)!r} != {v!r}"

        check(actual, subset)
        return self

    def assert_json_structure(self, keys: list[str], data: Any = None) -> TestResponse:
        target = self.json() if data is None else data
        for k in keys:
            assert k in target, f"Missing JSON key [{k}]"
        return self

    def assert_json_validation_errors(self, keys: str | list[str]) -> TestResponse:
        errs = self.json().get("errors", {})
        for k in (keys if isinstance(keys, list) else [keys]):
            assert k in errs, f"Expected validation error for [{k}]"
        return self


class TestCase:
    def __init__(self, velora_app: Any) -> None:
        self.app = velora_app
        self.client = TestClient(velora_app.fastapi, raise_server_exceptions=False)
        self._headers: dict[str, str] = {}
        self._acting_user: Any = None

    def acting_as(self, user: Any) -> TestCase:
        self._acting_user = user
        token = self.app.make("auth").issue_token(user)
        return self.with_token(token)

    def with_token(self, token: str) -> TestCase:
        self._headers["Authorization"] = f"Bearer {token}"
        return self

    def with_headers(self, headers: dict[str, str]) -> TestCase:
        self._headers.update(headers)
        return self

    def get(self, uri: str, headers: dict[str, str] | None = None) -> TestResponse:
        return TestResponse(self.client.get(uri, headers={**self._headers, **(headers or {})}))

    def get_json(self, uri: str, headers: dict[str, str] | None = None) -> TestResponse:
        return self.get(uri, {"Accept": "application/json", **(headers or {})})

    def post_json(self, uri: str, data: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> TestResponse:
        return TestResponse(self.client.post(uri, json=data or {}, headers={**self._headers, "Accept": "application/json", **(headers or {})}))

    def put_json(self, uri: str, data: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> TestResponse:
        return TestResponse(self.client.put(uri, json=data or {}, headers={**self._headers, "Accept": "application/json", **(headers or {})}))

    def patch_json(self, uri: str, data: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> TestResponse:
        return TestResponse(self.client.patch(uri, json=data or {}, headers={**self._headers, "Accept": "application/json", **(headers or {})}))

    def delete_json(self, uri: str, headers: dict[str, str] | None = None) -> TestResponse:
        return TestResponse(self.client.delete(uri, headers={**self._headers, "Accept": "application/json", **(headers or {})}))
