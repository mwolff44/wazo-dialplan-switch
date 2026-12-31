# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

from functools import wraps
from types import SimpleNamespace

from flask import request, url_for
from wazo_confd.auth import required_acl
from wazo_confd.helpers.destination import DestinationValidator
from wazo_confd.helpers.restful import ConfdResource, build_tenant, is_recursive
from xivo.rest_api_helpers import APIException
from xivo_dao.alchemy.dialaction import Dialaction
from xivo_dao.helpers import errors
from xivo_dao.helpers.exception import InputError

from .exceptions import InvalidSwitch, StorageError, SwitchNotFound
from .schema import SwitchListSchema, SwitchSchema
from .storage import Destination, Switch


def translate_errors(func):
    """Map the plugin errors to the ones wazo-confd turns into HTTP responses."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except SwitchNotFound as exc:
            raise errors.not_found("DialplanSwitch", id=exc.switch_id)
        except InvalidSwitch as exc:
            raise InputError(errors.format_error(InputError.prefix, str(exc)))
        except StorageError as exc:
            raise APIException(500, str(exc), "dialplan-switch-storage")

    return wrapper


def _text(value):
    # confd loads some arguments as integers (a user id): the dialplan wants text.
    return None if value is None else str(value)


def to_destinations(form_positions):
    """Validate the destinations like confd does for an incall, then flatten them."""
    validator = DestinationValidator()
    destinations = []
    for position in form_positions:
        dialaction = Dialaction(**position)
        validator.validate(dialaction)
        destinations.append(
            Destination(
                dialaction.action,
                _text(dialaction.actionarg1),
                _text(dialaction.actionarg2),
            )
        )
    return destinations


def to_view(switch: Switch):
    """What ``SwitchSchema`` dumps: destinations are ``Dialaction`` objects."""
    return SimpleNamespace(
        id=switch.id,
        tenant_uuid=switch.tenant_uuid,
        exten=switch.exten,
        label=switch.label,
        positions=[
            Dialaction(
                action=position.action,
                actionarg1=position.actionarg1,
                actionarg2=position.actionarg2,
            )
            for position in switch.positions
        ],
    )


class _SwitchResource(ConfdResource):
    has_tenant_uuid = True

    def __init__(self, service):
        super().__init__()
        self.service = service

    def _tenant_uuids(self, recurse=True):
        return self._build_tenant_list({"recurse": recurse})


class SwitchList(_SwitchResource):
    @required_acl("confd.dialplan_switches.read")
    @translate_errors
    def get(self):
        switches = self.service.list(self._tenant_uuids(is_recursive()))
        items = [to_view(switch) for switch in switches]
        return SwitchListSchema().dump({"total": len(items), "items": items})

    @required_acl("confd.dialplan_switches.create")
    @translate_errors
    def post(self):
        form = SwitchSchema().load(request.get_json(force=True))
        positions = to_destinations(form["positions"])
        switch = self.service.create(build_tenant(), form["label"], positions)
        headers = {
            "Location": url_for("dialplan_switches", id=switch.id, _external=True)
        }
        return SwitchSchema().dump(to_view(switch)), 201, headers


class SwitchItem(_SwitchResource):
    @required_acl("confd.dialplan_switches.{id}.read")
    @translate_errors
    def get(self, id):
        switch = self.service.get(id, self._tenant_uuids())
        return SwitchSchema().dump(to_view(switch))

    @required_acl("confd.dialplan_switches.{id}.update")
    @translate_errors
    def put(self, id):
        form = SwitchSchema().load(request.get_json(force=True), partial=True)
        positions = form.get("positions")
        if positions is not None:
            positions = to_destinations(positions)
        self.service.update(id, self._tenant_uuids(), form.get("label"), positions)
        return "", 204

    @required_acl("confd.dialplan_switches.{id}.delete")
    @translate_errors
    def delete(self, id):
        self.service.delete(id, self._tenant_uuids())
        return "", 204
