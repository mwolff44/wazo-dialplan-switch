# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

from wazo_dialplan_switch.service import SwitchService
from wazo_dialplan_switch.storage import Destination, SwitchStorage

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"

USER = Destination("user", "12")
VOICEMAIL = Destination("voicemail", "3")
SOUND = Destination("sound", "closed", "skip")
POSITIONS = [USER, VOICEMAIL, SOUND]


class Reloads:
    def __init__(self):
        self.count = 0
        self.fail = False

    def __call__(self):
        if self.fail:
            raise RuntimeError("sysconfd down")
        self.count += 1


def build_service(tmp_path, taken=(), **kwargs):
    reload = Reloads()
    options = {
        "exten_prefix": "*79",
        "features_context": "xivo-features",
        "check_tenant": True,
        "taken_extens": lambda: list(taken),
        "reload": reload,
    }
    options.update(kwargs)
    storage = SwitchStorage(tmp_path / "switches")
    return SwitchService(storage, **options), storage, reload
