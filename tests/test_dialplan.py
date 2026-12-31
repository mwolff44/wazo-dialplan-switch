# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

import pytest

from wazo_dialplan_switch import dialplan
from wazo_dialplan_switch.exceptions import InvalidSwitch
from wazo_dialplan_switch.storage import Destination, Switch

from .fakes import POSITIONS, TENANT

SWITCH = Switch(1, TENANT, "Standard", "*791", POSITIONS)


def render(*switches, **kwargs):
    return dialplan.render(switches, "xivo-features", **kwargs)


def test_nothing_to_render_gives_only_the_header():
    assert render() == dialplan.HEADER + "\n\n"


def test_routing_hands_each_position_to_forward():
    text = render(SWITCH)

    assert "[wazo-switch]" in text
    assert "exten = 1,1,Set(WAZO_SWITCH_POSITION=${DB(wazo-switch/1)})" in text
    assert "same  =   n,Gosub(forward,s,1(user,12,))" in text
    assert "same  =   n(pos2),Gosub(forward,s,1(voicemail,3,))" in text
    assert "same  =   n(pos3),Gosub(forward,s,1(sound,closed,skip))" in text


def test_toggle_cycles_and_sets_the_led_state():
    text = render(SWITCH)

    assert "[xivo-features]" in text
    assert "same  =   n,Set(DB(wazo-switch/1)=2)" in text
    assert "same  =   n,Set(DEVICE_STATE(Custom:*791)=INUSE)" in text
    assert "same  =   n,Set(DEVICE_STATE(Custom:*791)=RINGING)" in text
    assert "same  =   n,Set(DEVICE_STATE(Custom:*791)=NOT_INUSE)" in text
    assert "Playback(beep)" in text


def test_toggle_checks_the_tenant_by_default():
    text = render(SWITCH)

    assert f'"${{WAZO_TENANT_UUID}}" = "{TENANT}"]?ok:denied' in text
    assert "n(denied)" in text


def test_tenant_check_can_be_turned_off():
    text = render(SWITCH, check_tenant=False)

    assert "WAZO_TENANT_UUID" not in text
    assert "denied" not in text


def test_switches_are_rendered_in_id_order_in_one_section_each():
    other = Switch(2, TENANT, "Other", "*792", POSITIONS)

    text = render(other, SWITCH)

    assert text.count("[wazo-switch]") == 1
    assert text.count("[xivo-features]") == 1
    assert text.index("exten = 1,1") < text.index("exten = 2,1")
    assert text.index("exten = *791,1") < text.index("exten = *792,1")


def test_separators_are_escaped():
    switch = Switch(
        1, TENANT, "x", "*791", [Destination("queue", "4", "30;5;a,b"), *POSITIONS[1:]]
    )

    assert r"Gosub(forward,s,1(queue,4,30\;5\;a\,b))" in render(switch)


@pytest.mark.parametrize("value", ["${SHELL(rm -rf /)}", "a$[1]", "a\nb", "a\x00"])
def test_dangerous_text_is_refused(value):
    with pytest.raises(InvalidSwitch):
        dialplan.check_text(value, "positions[1]")


def test_unbalanced_parentheses_are_refused():
    with pytest.raises(InvalidSwitch):
        dialplan.check_text("Playback(a", "positions[1]")


def test_plain_and_none_values_are_accepted():
    dialplan.check_text(None, "x")
    dialplan.check_text("Playback(a;b)", "x")
