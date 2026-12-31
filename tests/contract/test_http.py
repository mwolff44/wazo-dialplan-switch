# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

import pytest
from flask import Flask, g
from flask_restful import Api
from xivo_dao.helpers import errors

from wazo_dialplan_switch import plugin as plugin_module
from wazo_dialplan_switch import resources as resources_module
from wazo_dialplan_switch import wiring as wiring_module
from wazo_dialplan_switch.storage import SwitchStorage

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
HEADERS = {"X-Auth-Token": "token"}

DESTINATIONS = [
    {"type": "user", "user_id": 12},
    {"type": "voicemail", "voicemail_id": 3},
    {"type": "hangup", "cause": "busy"},
]
BODY = {"label": "Standard", "positions": DESTINATIONS}


class FakeToken:
    def __init__(self, auth):
        self._auth = auth

    def check(self, token_uuid, required_acl, tenant=None):
        self._auth.acls.append(required_acl)
        return True

    def get(self, token_uuid):
        return {"metadata": {"tenant_uuid": TENANT}}

    def is_valid(self, token_uuid, tenant=None):
        return True


class FakeTenants:
    def list(self, tenant_uuid=None):
        return {"items": [{"uuid": TENANT, "name": "tenant"}]}


class FakeAuth:
    host = "auth"
    port = 9497

    def __init__(self):
        self.acls = []
        self.token = FakeToken(self)
        self.tenants = FakeTenants()

    def set_token(self, token):
        pass


class FakeDestinationValidator:
    """Stands for the database lookups (user 12 exists, user 404 does not)."""

    def validate(self, destination):
        if destination.action == "user" and str(destination.actionarg1) == "404":
            raise errors.param_not_found("actionarg1", "User")


class Harness:
    def __init__(self, tmp_path, monkeypatch):
        self.auth = FakeAuth()
        self.reloads = 0
        self.taken = []

        def reload():
            self.reloads += 1

        monkeypatch.setattr(wiring_module, "reload_dialplan", reload)
        monkeypatch.setattr(wiring_module, "taken_extens", lambda: self.taken)
        monkeypatch.setattr(
            resources_module, "DestinationValidator", FakeDestinationValidator
        )
        monkeypatch.setattr(resources_module, "build_tenant", lambda: TENANT)

        app = Flask(__name__)
        app.testing = True

        @app.before_request
        def inject_auth():
            g.auth_client = self.auth

        self.directory = tmp_path / "switches"
        plugin_module.Plugin().load(
            {
                "api": Api(app),
                "config": {"dialplan_switch": {"directory": str(self.directory)}},
            }
        )
        self.client = app.test_client()
        self.storage = SwitchStorage(self.directory)

    def get(self, url):
        return self.client.get(url, headers=HEADERS)

    def post(self, url, body):
        return self.client.post(url, json=body, headers=HEADERS)

    def put(self, url, body):
        return self.client.put(url, json=body, headers=HEADERS)

    def delete(self, url):
        return self.client.delete(url, headers=HEADERS)


@pytest.fixture
def http(tmp_path, monkeypatch):
    return Harness(tmp_path, monkeypatch)


def test_create_returns_the_switch_with_its_generated_code(http):
    response = http.post("/dialplan-switches", BODY)

    assert response.status_code == 201
    assert response.headers["Location"].endswith("/dialplan-switches/1")
    body = response.get_json()
    assert body["id"] == 1
    assert body["tenant_uuid"] == TENANT
    assert body["exten"] == "*791"
    assert body["label"] == "Standard"
    assert [
        (p["type"], p.get("user_id") or p.get("voicemail_id") or p.get("cause"))
        for p in body["positions"]
    ] == [("user", 12), ("voicemail", 3), ("hangup", "busy")]
    assert body["routing"] == {
        "type": "extension",
        "exten": "1",
        "context": "wazo-switch",
    }
    assert http.auth.acls == ["confd.dialplan_switches.create"]
    assert http.reloads == 1


def test_create_writes_the_dialplan_in_confd_action_format(http):
    http.post("/dialplan-switches", BODY)

    text = (http.directory / "dialplan.conf").read_text()
    assert "Gosub(forward,s,1(user,12,))" in text
    assert "Gosub(forward,s,1(voicemail,3,))" in text
    assert "Gosub(forward,s,1(endcall:busy,,))" in text


def test_the_routing_given_back_is_a_valid_incall_destination(http):
    from marshmallow import Schema
    from wazo_confd.helpers.destination import DestinationField

    class Probe(Schema):
        destination = DestinationField(required=True)

    routing = http.post("/dialplan-switches", BODY).get_json()["routing"]

    loaded = Probe().load({"destination": routing})
    assert loaded["destination"] == {
        "type": "extension",
        "actionarg1": "1",
        "actionarg2": "wazo-switch",
    }


def test_create_refuses_other_than_three_positions(http):
    response = http.post("/dialplan-switches", {**BODY, "positions": DESTINATIONS[:2]})

    assert response.status_code == 400
    assert http.reloads == 0


def test_create_refuses_a_missing_label(http):
    assert (
        http.post("/dialplan-switches", {"positions": DESTINATIONS}).status_code == 400
    )


def test_create_refuses_an_unknown_destination_type(http):
    bad = [{"type": "nope"}, *DESTINATIONS[1:]]

    assert (
        http.post("/dialplan-switches", {**BODY, "positions": bad}).status_code == 400
    )


def test_create_refuses_a_destination_that_does_not_exist(http):
    bad = [{"type": "user", "user_id": 404}, *DESTINATIONS[1:]]

    response = http.post("/dialplan-switches", {**BODY, "positions": bad})

    assert response.status_code == 400
    assert http.storage.list() == []


def test_create_refuses_a_dangerous_custom_destination(http):
    bad = [{"type": "custom", "command": "Playback(${SHELL(id)})"}, *DESTINATIONS[1:]]

    response = http.post("/dialplan-switches", {**BODY, "positions": bad})

    assert response.status_code == 400
    assert http.storage.list() == []


def test_exten_is_not_writable(http):
    response = http.post("/dialplan-switches", {**BODY, "exten": "1234"})

    assert response.get_json()["exten"] == "*791"


def test_taken_codes_are_skipped(http):
    http.taken = ["*791"]

    assert http.post("/dialplan-switches", BODY).get_json()["exten"] == "*792"


def test_get_and_list(http):
    http.post("/dialplan-switches", BODY)

    one = http.get("/dialplan-switches/1")
    many = http.get("/dialplan-switches")

    assert one.status_code == 200 and one.get_json()["label"] == "Standard"
    assert many.status_code == 200
    assert many.get_json()["total"] == 1
    assert many.get_json()["items"][0]["id"] == 1
    assert http.auth.acls[-2:] == [
        "confd.dialplan_switches.1.read",
        "confd.dialplan_switches.read",
    ]


def test_get_unknown_is_404(http):
    assert http.get("/dialplan-switches/9").status_code == 404


def test_switch_of_another_tenant_is_invisible(http):
    http.post("/dialplan-switches", BODY)
    switch = http.storage.get(1)
    switch.tenant_uuid = OTHER_TENANT
    http.storage.save(switch)

    assert http.get("/dialplan-switches/1").status_code == 404
    assert http.get("/dialplan-switches").get_json()["total"] == 0
    assert http.put("/dialplan-switches/1", {"label": "x"}).status_code == 404
    assert http.delete("/dialplan-switches/1").status_code == 404


def test_put_updates_label_and_positions(http):
    http.post("/dialplan-switches", BODY)
    new = [{"type": "group", "group_id": 5}, *DESTINATIONS[1:]]

    response = http.put("/dialplan-switches/1", {"label": "Renamed", "positions": new})

    assert response.status_code == 204
    saved = http.get("/dialplan-switches/1").get_json()
    assert saved["label"] == "Renamed"
    assert saved["positions"][0]["type"] == "group"
    assert saved["exten"] == "*791"
    assert http.auth.acls.count("confd.dialplan_switches.1.update") == 1


def test_put_label_only_keeps_positions(http):
    http.post("/dialplan-switches", BODY)

    http.put("/dialplan-switches/1", {"label": "Renamed"})

    assert http.get("/dialplan-switches/1").get_json()["positions"][0]["user_id"] == 12


def test_delete_removes_the_switch_and_its_dialplan(http):
    http.post("/dialplan-switches", BODY)

    response = http.delete("/dialplan-switches/1")

    assert response.status_code == 204
    assert http.get("/dialplan-switches/1").status_code == 404
    assert "*791" not in (http.directory / "dialplan.conf").read_text()
    assert http.auth.acls[-2] == "confd.dialplan_switches.1.delete"
