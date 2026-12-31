# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

from marshmallow import fields, post_dump
from marshmallow.validate import Length
from wazo_confd.helpers.destination import DestinationField
from wazo_confd.helpers.mallow import BaseSchema

from .dialplan import ROUTING_CONTEXT
from .storage import POSITIONS


class SwitchSchema(BaseSchema):
    id = fields.Integer(dump_only=True)
    tenant_uuid = fields.String(dump_only=True)
    exten = fields.String(dump_only=True)
    label = fields.String(required=True, validate=Length(min=1, max=128))
    positions = fields.List(
        DestinationField(),
        required=True,
        validate=Length(equal=POSITIONS),
    )

    @post_dump
    def add_routing(self, data, **kwargs):
        # The destination to give to an incall (or any other destination field).
        data["routing"] = {
            "type": "extension",
            "exten": str(data["id"]),
            "context": ROUTING_CONTEXT,
        }
        return data


class SwitchListSchema(BaseSchema):
    total = fields.Integer(dump_only=True)
    items = fields.Nested(SwitchSchema, many=True, dump_only=True)
