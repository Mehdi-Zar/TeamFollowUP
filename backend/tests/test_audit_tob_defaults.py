"""Insecure defaults found by the Trail of Bits insecure-defaults audit.

The session key, the demo accounts, the Secure cookie flag and the metrics
endpoint each had a default that was fine on a laptop and dangerous anywhere
else. Each test pins the safer behaviour.
"""
from types import SimpleNamespace

import pytest

from app import server
from app.config import MIN_SECRET_KEY_LENGTH, Settings, settings, weak_secret_key


# The session key -------------------------------------------------------------

def test_the_published_default_and_short_keys_are_weak():
    assert weak_secret_key("change-me-in-prod-please-32chars-min-secret")
    assert weak_secret_key("")
    assert weak_secret_key(None)
    assert weak_secret_key("x" * (MIN_SECRET_KEY_LENGTH - 1))
    assert not weak_secret_key("a" * MIN_SECRET_KEY_LENGTH)


def test_the_server_refuses_to_start_on_a_weak_key(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "change-me-in-prod-please-32chars-min-secret")
    started = []
    monkeypatch.setattr(server.uvicorn.Server, "run", lambda self: started.append(True))
    with pytest.raises(SystemExit):
        server.main()
    assert started == []


# The demo dataset -----------------------------------------------------------

def test_the_demo_dataset_is_off_unless_asked(monkeypatch):
    for var in ("SEED_DEMO", "SEED_DEMO_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    s = Settings(_env_file=None)
    assert s.seed_demo is False and s.seed_demo_password == ""


def test_seed_never_uses_the_word_demo_as_a_password():
    import inspect
    from app import seed
    src = inspect.getsource(seed.run_seed)
    assert 'hash_password("demo")' not in src and "hash_password('demo')" not in src


# The Secure cookie flag -----------------------------------------------------

def test_an_https_public_url_makes_the_cookies_secure(monkeypatch):
    monkeypatch.delenv("COOKIE_SECURE", raising=False)
    assert Settings(_env_file=None, public_base_url="https://tfu.example.com").cookie_secure is True
    assert Settings(_env_file=None, public_base_url="http://localhost:8000").cookie_secure is False
    assert Settings(_env_file=None).cookie_secure is False
    # Said explicitly, it wins.
    assert Settings(_env_file=None, public_base_url="https://tfu.example.com",
                    cookie_secure=False).cookie_secure is False


# The metrics endpoint -------------------------------------------------------

def _req(host):
    return SimpleNamespace(client=SimpleNamespace(host=host) if host else None)


def test_metrics_without_a_token_are_for_internal_clients_only():
    from app.main import _internal_client
    for host in ("127.0.0.1", "10.4.0.12", "172.18.0.3", "192.168.1.20", "::1", "testclient"):
        assert _internal_client(_req(host)), host
    for host in ("1.1.1.1", "8.8.8.8", "2001:4860:4860::8888", "", "evil.example"):
        assert not _internal_client(_req(host)), host
