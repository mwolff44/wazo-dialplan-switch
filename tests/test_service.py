# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

import pytest

from wazo_dialplan_switch.exceptions import InvalidSwitch, SwitchNotFound
from wazo_dialplan_switch.storage import Destination

from .fakes import OTHER_TENANT, POSITIONS, TENANT, build_service


def test_create_generates_the_code_from_the_prefix_and_the_id(tmp_path):
    service, storage, reload = build_service(tmp_path)

    first = service.create(TENANT, "A", POSITIONS)
    second = service.create(TENANT, "B", POSITIONS)

    assert (first.id, first.exten) == (1, "*791")
    assert (second.id, second.exten) == (2, "*792")
    assert reload.count == 2
    text = (storage.directory / "dialplan.conf").read_text()
    assert "exten = *791,1" in text and "exten = *792,1" in text


def test_ids_are_global_across_tenants_so_codes_never_collide(tmp_path):
    service, _, _ = build_service(tmp_path)

    first = service.create(TENANT, "A", POSITIONS)
    second = service.create(OTHER_TENANT, "B", POSITIONS)

    assert first.exten != second.exten


def test_a_freed_id_is_reused(tmp_path):
    service, _, _ = build_service(tmp_path)
    service.create(TENANT, "A", POSITIONS)
    service.create(TENANT, "B", POSITIONS)
    service.delete(1, None)

    assert service.create(TENANT, "C", POSITIONS).id == 1


def test_codes_already_taken_are_skipped(tmp_path):
    # *791 is a literal extension, *792 is covered by a pattern.
    service, _, _ = build_service(tmp_path, taken=["*791", "_*79[2]"])

    switch = service.create(TENANT, "A", POSITIONS)

    assert switch.exten == "*793"
    assert switch.id == 3


def test_a_feature_pattern_covering_the_prefix_is_skipped_every_time(tmp_path):
    service, _, _ = build_service(tmp_path, taken=["_*79."])

    with pytest.raises(InvalidSwitch, match="exten_prefix"):
        service.create(TENANT, "A", POSITIONS)


def test_create_needs_exactly_three_positions(tmp_path):
    service, _, _ = build_service(tmp_path)

    with pytest.raises(InvalidSwitch):
        service.create(TENANT, "A", POSITIONS[:2])


def test_create_refuses_dangerous_destinations(tmp_path):
    service, storage, _ = build_service(tmp_path)
    bad = [Destination("custom", "Exec(${SHELL(id)})"), *POSITIONS[1:]]

    with pytest.raises(InvalidSwitch):
        service.create(TENANT, "A", bad)

    assert storage.list() == []


def test_create_refuses_a_tenant_that_is_not_a_uuid(tmp_path):
    service, _, _ = build_service(tmp_path)

    with pytest.raises(InvalidSwitch):
        service.create('x"]', "A", POSITIONS)


def test_failed_reload_rolls_back_the_creation(tmp_path):
    service, storage, reload = build_service(tmp_path)
    reload.fail = True

    with pytest.raises(RuntimeError):
        service.create(TENANT, "A", POSITIONS)

    assert storage.list() == []
    assert "exten" not in (storage.directory / "dialplan.conf").read_text()


def test_get_and_list_are_limited_to_the_tenants(tmp_path):
    service, _, _ = build_service(tmp_path)
    mine = service.create(TENANT, "A", POSITIONS)
    theirs = service.create(OTHER_TENANT, "B", POSITIONS)

    assert [s.id for s in service.list([TENANT])] == [mine.id]
    assert [s.id for s in service.list(None)] == [mine.id, theirs.id]
    assert service.get(mine.id, [TENANT]).label == "A"
    with pytest.raises(SwitchNotFound):
        service.get(theirs.id, [TENANT])
    with pytest.raises(SwitchNotFound):
        service.get(99, None)


def test_update_changes_label_and_positions_but_not_the_code(tmp_path):
    service, storage, reload = build_service(tmp_path)
    created = service.create(TENANT, "A", POSITIONS)
    new_positions = [Destination("group", "5"), *POSITIONS[1:]]

    service.update(created.id, [TENANT], "Renamed", new_positions)

    saved = storage.get(created.id)
    assert (saved.label, saved.exten) == ("Renamed", "*791")
    assert saved.positions[0] == Destination("group", "5")
    assert (
        "Gosub(forward,s,1(group,5,))"
        in (storage.directory / "dialplan.conf").read_text()
    )
    assert reload.count == 2


def test_update_can_leave_label_or_positions_alone(tmp_path):
    service, storage, _ = build_service(tmp_path)
    created = service.create(TENANT, "A", POSITIONS)

    service.update(created.id, [TENANT], None, None)

    assert storage.get(created.id) == created


def test_update_of_another_tenant_is_not_found(tmp_path):
    service, _, _ = build_service(tmp_path)
    theirs = service.create(OTHER_TENANT, "B", POSITIONS)

    with pytest.raises(SwitchNotFound):
        service.update(theirs.id, [TENANT], "x", None)


def test_failed_reload_rolls_back_the_update(tmp_path):
    service, storage, reload = build_service(tmp_path)
    created = service.create(TENANT, "A", POSITIONS)
    reload.fail = True

    with pytest.raises(RuntimeError):
        service.update(created.id, [TENANT], "Renamed", None)

    assert storage.get(created.id).label == "A"


def test_delete_removes_the_switch_and_its_dialplan(tmp_path):
    service, storage, reload = build_service(tmp_path)
    created = service.create(TENANT, "A", POSITIONS)

    service.delete(created.id, [TENANT])

    assert storage.get(created.id) is None
    assert "*791" not in (storage.directory / "dialplan.conf").read_text()
    assert reload.count == 2


def test_failed_reload_rolls_back_the_delete(tmp_path):
    service, storage, reload = build_service(tmp_path)
    created = service.create(TENANT, "A", POSITIONS)
    reload.fail = True

    with pytest.raises(RuntimeError):
        service.delete(created.id, [TENANT])

    assert storage.get(created.id) == created
    assert "*791" in (storage.directory / "dialplan.conf").read_text()


def test_delete_of_another_tenant_is_not_found(tmp_path):
    service, storage, _ = build_service(tmp_path)
    theirs = service.create(OTHER_TENANT, "B", POSITIONS)

    with pytest.raises(SwitchNotFound):
        service.delete(theirs.id, [TENANT])

    assert storage.get(theirs.id) is not None
