# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

"""Builds the switch service on top of wazo-confd / xivo-dao."""

import re

from wazo_confd import sysconfd
from xivo_dao.resources.extension import dao as extension_dao
from xivo_dao.resources.feature_extension import dao as feature_extension_dao

from .service import SwitchService
from .storage import DEFAULT_DIRECTORY, SwitchStorage

_EXTEN_PREFIX = re.compile(r"^[0-9*#]{1,16}\Z")
_CONTEXT = re.compile(r"^[a-zA-Z0-9_-]{1,79}\Z")
# Extensions of these types live in contexts that phones do not dial from.
_IGNORED_TYPES = ("incall", "outcall")


def taken_extens():
    """Every code that the code of a switch must not collide with."""
    for extension in extension_dao.find_all_by():
        if extension.type not in _IGNORED_TYPES:
            yield extension.exten
    for feature in feature_extension_dao.find_all_by():
        yield feature.exten


def reload_dialplan():
    sysconfd.exec_request_handlers({"ipbx": ["dialplan reload"]})


def build_service(config):
    settings = config.get("dialplan_switch") or {}
    prefix = str(settings.get("exten_prefix", "*79"))
    context = str(settings.get("features_context", "xivo-features"))
    if not _EXTEN_PREFIX.match(prefix):
        raise ValueError(f"dialplan_switch.exten_prefix: invalid value {prefix!r}")
    if not _CONTEXT.match(context):
        raise ValueError(f"dialplan_switch.features_context: invalid value {context!r}")
    return SwitchService(
        SwitchStorage(settings.get("directory", DEFAULT_DIRECTORY)),
        exten_prefix=prefix,
        features_context=context,
        check_tenant=bool(settings.get("check_tenant", True)),
        taken_extens=taken_extens,
        reload=reload_dialplan,
    )
