# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

import pytest

from wazo_dialplan_switch.patterns import matches


@pytest.mark.parametrize(
    "pattern, exten, expected",
    [
        ("*791", "*791", True),
        ("*791", "*7911", False),
        ("_*735.", "*7351", True),
        ("_*735.", "*735", False),
        ("_*735.", "*791", False),
        ("_*37.", "*3712", True),
        ("_X.", "1234", True),
        ("_X.", "*791", False),
        ("_.", "*791", True),
        ("_*7!", "*791", True),
        ("_*7!", "*7", True),
        ("_Z.", "0123", False),
        ("_N.", "1234", False),
        ("_[1-5]XX", "312", True),
        ("_[1-5]XX", "612", False),
        ("_*9[0-3]", "*92", True),
        ("_*9[0-3]", "*94", False),
        ("_*-79.", "*791", True),
    ],
)
def test_matches(pattern, exten, expected):
    assert matches(pattern, exten) is expected


def test_unreadable_pattern_counts_as_a_collision():
    assert matches("_*[", "*791") is True
