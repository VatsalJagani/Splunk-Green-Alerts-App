"""Run bin/green_alert_cmd.py outside Splunk.

`splunk.rest` and `splunk.clilib` only exist inside Splunk, so they are replaced with
small fakes. The fake REST layer is an in-memory KVStore that follows the documented
storage/collections/data endpoints closely enough to exercise the command's logic.
"""
import json
import os
import sys
import types
import urllib.parse
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))


class FakeKVStore:
    PREFIX = "/servicesNS/nobody/green_alerts_app/storage/collections/data/"

    def __init__(self):
        self.collections = {}
        self.calls = []

    def _error(self, status):
        raise RuntimeError(f"HTTP {status}")

    def simpleRequest(self, path, method="GET", sessionKey=None, jsonargs=None, postargs=None, raiseAllErrors=False):
        assert sessionKey, "a session key is required"
        url = urllib.parse.urlsplit(path)
        assert url.path.startswith(self.PREFIX), url.path
        params = dict(urllib.parse.parse_qsl(url.query))
        assert params.get("output_mode") == "json"
        rest_of_path = url.path[len(self.PREFIX):]
        # A raw "/" inside the key would make it a different endpoint.
        parts = rest_of_path.split("/")
        assert len(parts) <= 2, f"unexpected path segments: {parts}"
        collection = self.collections.setdefault(parts[0], {})
        key = urllib.parse.unquote(parts[1]) if len(parts) == 2 else None
        self.calls.append((method, parts[0], key, params, postargs))

        if method == "GET":
            if key not in collection:
                self._error(404)
            return None, json.dumps(collection[key])
        if method == "POST" and key is None:
            data = json.loads(jsonargs)
            if data["_key"] in collection:
                self._error(409)
            collection[data["_key"]] = data
            return None, json.dumps({"_key": data["_key"]})
        if method == "POST":
            if key not in collection:
                self._error(404)
            collection[key] = {"_key": key, **json.loads(jsonargs)}
            return None, json.dumps({"_key": key})
        if method == "DELETE" and key is None:
            if postargs:
                self._error(400)  # body arguments are not how the KVStore takes a query
            if "query" not in params:
                collection.clear()  # Splunk deletes the whole collection
                return None, ""
            query = json.loads(params["query"])
            for k in [k for k, v in collection.items() if all(v.get(f) == val for f, val in query.items())]:
                del collection[k]
            return None, ""
        self._error(405)


@pytest.fixture
def kvstore(monkeypatch):
    store = FakeKVStore()
    splunk = types.ModuleType("splunk")
    rest = types.ModuleType("splunk.rest")
    rest.simpleRequest = store.simpleRequest
    clilib = types.ModuleType("splunk.clilib")
    bundle_paths = types.ModuleType("splunk.clilib.bundle_paths")
    bundle_paths.make_splunkhome_path = lambda parts: os.path.join(str(os.environ.get("TMPDIR", "/tmp")), "greenalert-test", *parts)
    splunk.rest, splunk.clilib, clilib.bundle_paths = rest, clilib, bundle_paths
    for name, module in {"splunk": splunk, "splunk.rest": rest, "splunk.clilib": clilib, "splunk.clilib.bundle_paths": bundle_paths}.items():
        monkeypatch.setitem(sys.modules, name, module)
    sys.modules.pop("green_alert_cmd", None)
    return store


@pytest.fixture
def run(kvstore):
    import green_alert_cmd

    def _run(records, alertname="Disk full", groupbyfields=None, statusfield="status", label=None):
        cmd = green_alert_cmd.GreenAlertCommand()
        cmd.alertname = alertname
        cmd.statusfield = statusfield
        if groupbyfields is not None:
            cmd.groupbyfields = groupbyfields
        cmd._search_results_info = SimpleNamespace(auth_token="session-key", label=label)
        errors = []
        cmd.write_error = lambda msg, *a: errors.append(msg % a if a else msg)
        out = list(cmd.stream([dict(r) for r in records]))
        assert not errors, errors
        return out

    return _run
