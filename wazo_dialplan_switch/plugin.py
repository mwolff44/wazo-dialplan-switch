# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

from .resources import SwitchItem, SwitchList
from .wiring import build_service


class Plugin:
    def load(self, dependencies):
        api = dependencies["api"]
        service = build_service(dependencies["config"])

        api.add_resource(
            SwitchList,
            "/dialplan-switches",
            resource_class_args=(service,),
        )
        api.add_resource(
            SwitchItem,
            "/dialplan-switches/<int:id>",
            endpoint="dialplan_switches",
            resource_class_args=(service,),
        )
