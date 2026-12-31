# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

import json
import os

import pytest

from wazo_dialplan_switch.exceptions import StorageError
from wazo_dialplan_switch.storage import Destination, Switch, SwitchStorage

from .fakes import POSITIONS, TENANT


@pytest.fixture
def storage(tmp_path):
    return SwitchStorage(tmp_path / "switches")


def make(switch_id=1):
    return Switch(switch_id, TENANT, "Standard", f"*79{switch_id}", POSITIONS)


def test_missing_directory_is_an_empty_list(storage):
    assert storage.list() == []
    assert storage.get(1) is None


def test_save_then_get_roundtrip(storage):
    storage.save(make())

    assert storage.get(1) == make()
    assert storage.get(1).positions[2] == Destination("sound", "closed", "skip")


def test_list_is_sorted_by_id_and_ignores_other_files(storage):
    storage.save(make(10))
    storage.save(make(2))
    (storage.directory / "notes.txt").write_text("x")

    assert [switch.id for switch in storage.list()] == [2, 10]


def test_delete_is_idempotent(storage):
    storage.save(make())

    storage.delete(1)
    storage.delete(1)

    assert storage.get(1) is None


def test_files_have_the_expected_modes(storage):
    storage.save(make())
    storage.write_dialplan("x\n")

    assert os.stat(storage.directory / "1.json").st_mode & 0o777 == 0o640
    # Asterisk runs as another user.
    assert os.stat(storage.directory / "dialplan.conf").st_mode & 0o777 == 0o644


def test_no_temporary_file_is_left_behind(storage):
    storage.save(make())
    storage.write_dialplan("x\n")

    assert sorted(os.listdir(storage.directory)) == ["1.json", "dialplan.conf"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda raw: raw.update(version=2),
        lambda raw: raw.update(id=0),
        lambda raw: raw.update(id=True),
        lambda raw: raw.pop("tenant_uuid"),
        lambda raw: raw.update(label=""),
        lambda raw: raw.update(positions=raw["positions"][:2]),
        lambda raw: raw.update(positions=[{"nope": 1}] * 3),
        lambda raw: raw["positions"][0].update(actionarg1=12),
    ],
)
def test_corrupted_file_is_a_storage_error(storage, mutate):
    storage.save(make())
    path = storage.directory / "1.json"
    raw = json.loads(path.read_text())
    mutate(raw)
    path.write_text(json.dumps(raw))

    with pytest.raises(StorageError):
        storage.get(1)


def test_invalid_json_is_a_storage_error(storage):
    storage.save(make())
    (storage.directory / "1.json").write_text("{")

    with pytest.raises(StorageError):
        storage.list()


def test_lock_can_be_taken_twice_in_a_row(storage):
    with storage.lock():
        pass
    with storage.lock():
        pass
