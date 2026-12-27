"""Packaging resolves a public branch head even when GitHub's REST quota refuses the API IP."""

from __future__ import annotations

import httpx
import pytest
from davdeploy.integrations import PublicGitHubRepositoryReader
from davdeploy.service import ProductService

HEAD = "9fb633c837c953f6a2144c8055d20eb8747fbd5f"
ADVERTISEMENT = (
    "001e# service=git-upload-pack\n0000"
    f"0159{HEAD} HEAD\x00multi_ack symref=HEAD:refs/heads/main\n"
    f"003d{HEAD} refs/heads/main\n"
    f"0040{'a' * 40} refs/heads/feature/x\n0000"
)


def _service() -> ProductService:
    service = object.__new__(ProductService)
    service.public_github = PublicGitHubRepositoryReader()
    return service


def _github(api_status: int, calls: list[str]):
    def get(url, **kwargs):
        calls.append(url)
        request = httpx.Request("GET", url)
        if "api.github.com" in url:
            return httpx.Response(api_status, json={"sha": HEAD} if api_status == 200 else {"message": "rate limit"},
                                  request=request)
        return httpx.Response(200, text=ADVERTISEMENT, request=request)
    return get


def test_the_rest_api_answers_first(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("davdeploy.service.httpx.get", _github(200, calls))
    assert _service()._resolve_public_commit("https://github.com/acme/app", "main") == HEAD
    assert len(calls) == 1


@pytest.mark.parametrize("status", [403, 429])
def test_a_refused_api_falls_back_to_the_git_ref_advertisement(monkeypatch, status):
    calls: list[str] = []
    monkeypatch.setattr("davdeploy.service.httpx.get", _github(status, calls))
    service = _service()
    assert service._resolve_public_commit("https://github.com/acme/app", "main") == HEAD
    assert service._resolve_public_commit("https://github.com/acme/app", "feature/x") == "a" * 40
    assert service._resolve_public_commit("https://github.com/acme/app", HEAD.upper()) == HEAD
    assert calls[1] == "https://github.com/acme/app.git/info/refs"
    with pytest.raises(ValueError):
        service._resolve_public_commit("https://github.com/acme/app", "missing")


def test_a_missing_repository_is_not_retried(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("davdeploy.service.httpx.get", _github(404, calls))
    with pytest.raises(httpx.HTTPStatusError):
        _service()._resolve_public_commit("https://github.com/acme/app", "main")
    assert len(calls) == 1
