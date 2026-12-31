# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

"""One JSON file per switch, plus the generated dialplan (no database table).

``<directory>/<id>.json``::

    {"version": 1, "id": 1, "tenant_uuid": "...", "label": "Standard",
     "exten": "*791",
     "positions": [{"action": "user", "actionarg1": "12", "actionarg2": null},
                   {"action": "voicemail", "actionarg1": "3", "actionarg2": null},
                   {"action": "sound", "actionarg1": "closed", "actionarg2": null}]}

``action``/``actionarg1``/``actionarg2`` are the columns of the ``dialaction``
table: exactly what the ``forward`` dialplan context expects.

Writes are atomic (temporary file + ``os.replace``). ``lock`` serialises the
read-modify-write cycles with ``flock``. Asterisk reads ``dialplan.conf`` (mode
644) through a symlink created by ``wazo/rules``.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .exceptions import StorageError

CONFIG_VERSION = 1
DEFAULT_DIRECTORY = "/var/lib/wazo-dialplan-switch"
DIALPLAN_FILE = "dialplan.conf"
LOCK_FILE = ".lock"
POSITIONS = 3
_CONFIG_FILE = re.compile(r"^(\d+)\.json$")


@dataclass(frozen=True)
class Destination:
    action: str
    actionarg1: str | None = None
    actionarg2: str | None = None


@dataclass
class Switch:
    id: int
    tenant_uuid: str
    label: str
    exten: str
    positions: list[Destination]


def _optional_str(value: object, name: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise StorageError(f"invalid {name}: {value!r}")


def _decode(raw: object) -> Switch:
    if not isinstance(raw, dict):
        raise StorageError("switch must be a JSON object")
    if raw.get("version") != CONFIG_VERSION:
        raise StorageError(f"unsupported version: {raw.get('version')!r}")
    switch_id = raw.get("id")
    if not isinstance(switch_id, int) or isinstance(switch_id, bool) or switch_id < 1:
        raise StorageError(f"invalid id: {switch_id!r}")
    for name in ("tenant_uuid", "label", "exten"):
        if not isinstance(raw.get(name), str) or not raw[name]:
            raise StorageError(f"missing {name}")
    positions_raw = raw.get("positions")
    if not isinstance(positions_raw, list) or len(positions_raw) != POSITIONS:
        raise StorageError(f"positions must be a list of {POSITIONS} destinations")
    positions = []
    for entry in positions_raw:
        if not isinstance(entry, dict) or not isinstance(entry.get("action"), str):
            raise StorageError(f"invalid position: {entry!r}")
        positions.append(
            Destination(
                entry["action"],
                _optional_str(entry.get("actionarg1"), "actionarg1"),
                _optional_str(entry.get("actionarg2"), "actionarg2"),
            )
        )
    return Switch(
        id=switch_id,
        tenant_uuid=raw["tenant_uuid"],
        label=raw["label"],
        exten=raw["exten"],
        positions=positions,
    )


def _encode(switch: Switch) -> dict:
    return {
        "version": CONFIG_VERSION,
        "id": switch.id,
        "tenant_uuid": switch.tenant_uuid,
        "label": switch.label,
        "exten": switch.exten,
        "positions": [
            {
                "action": position.action,
                "actionarg1": position.actionarg1,
                "actionarg2": position.actionarg2,
            }
            for position in switch.positions
        ],
    }


class SwitchStorage:
    def __init__(self, directory: str | os.PathLike = DEFAULT_DIRECTORY) -> None:
        self.directory = Path(directory)

    def _path(self, switch_id: int) -> Path:
        return self.directory / f"{switch_id}.json"

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            handle = open(self.directory / LOCK_FILE, "a")
        except OSError as exc:
            raise StorageError(f"cannot open {self.directory}: {exc}") from exc
        with handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def list(self) -> list[Switch]:
        try:
            names = sorted(os.listdir(self.directory))
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise StorageError(f"cannot read {self.directory}: {exc}") from exc
        switches = []
        for name in names:
            match = _CONFIG_FILE.match(name)
            if match:
                switches.append(self._read(self.directory / name))
        return sorted(switches, key=lambda switch: switch.id)

    def get(self, switch_id: int) -> Switch | None:
        path = self._path(switch_id)
        if not path.exists():
            return None
        return self._read(path)

    @staticmethod
    def _read(path: Path) -> Switch:
        try:
            return _decode(json.loads(path.read_text()))
        except (OSError, ValueError, StorageError) as exc:
            raise StorageError(f"{path}: {exc}") from exc

    def save(self, switch: Switch) -> None:
        text = json.dumps(_encode(switch), indent=2, sort_keys=True) + "\n"
        self._write(self._path(switch.id), text, 0o640)

    def delete(self, switch_id: int) -> None:
        try:
            self._path(switch_id).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise StorageError(f"cannot delete switch {switch_id}: {exc}") from exc

    def write_dialplan(self, text: str) -> None:
        # Asterisk runs as another user: the file must be world readable.
        self._write(self.directory / DIALPLAN_FILE, text, 0o644)

    def _write(self, path: Path, text: str, mode: int) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".tmp-")
            try:
                with os.fdopen(fd, "w") as handle:
                    handle.write(text)
                os.chmod(tmp, mode)
                os.replace(tmp, path)
            except BaseException:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
                raise
        except OSError as exc:
            raise StorageError(f"cannot write {path}: {exc}") from exc
