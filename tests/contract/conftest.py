# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

"""Contract tests against the real wazo-confd and xivo-dao code.

They are skipped when those packages are not importable. Run them with
``scripts/contract-tests.sh``.
"""

collect_ignore: list[str] = []

try:
    import wazo_confd.helpers.restful  # noqa: F401

    # Dumping a destination nests these schemas, which the registry only knows
    # once confd has loaded the matching plugins.
    import wazo_confd.plugins.group.schema  # noqa: F401
    import wazo_confd.plugins.user.schema  # noqa: F401
    import wazo_confd.plugins.voicemail.schema  # noqa: F401
    import xivo_dao.alchemy.all  # noqa: F401
except ImportError:
    collect_ignore.extend(["test_http.py"])
