# -*- coding: utf-8 -*-
"""Shared pytest fixtures: fresh temp DB + test client with CSRF handling."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from canon import create_app  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    db_path = str(tmp_path / "test.db")
    a = create_app({"DATABASE": db_path, "SECRET_KEY": "test-secret-key"})
    return a


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def csrf(client):
    """Return a GET / first (creates session csrf), then read the token."""
    client.get("/")
    with client.session_transaction() as sess:
        return sess.get("_csrf", "")


def post_json(client, path, payload, token=None, headers=None):
    h = dict(headers or {})
    if token:
        h["X-CSRF-Token"] = token
    r = client.post(path, json=payload, headers=h)
    return r


def post_form(client, path, data, token=None, headers=None):
    h = dict(headers or {})
    if token:
        h["X-CSRF-Token"] = token
    r = client.post(path, data=data, headers=h)
    return r


def fresh_csrf(client):
    client.get("/")
    with client.session_transaction() as sess:
        return sess.get("_csrf", "")
