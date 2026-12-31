# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+

"""Business rules of the switches.

Wazo-free on purpose: the storage, the list of codes already taken and the
dialplan reload are injected, so the service is testable in isolation.
Destinations arrive already validated by confd (see ``resources.py``).
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable, Iterable

from . import dialplan
from .exceptions import InvalidSwitch, SwitchNotFound
from .patterns import matches
from .storage import POSITIONS, Destination, Switch, SwitchStorage

MAX_ATTEMPTS = 100
_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")


class SwitchService:
    def __init__(
        self,
        storage: SwitchStorage,
        *,
        exten_prefix: str,
        features_context: str,
        check_tenant: bool,
        taken_extens: Callable[[], Iterable[str]],
        reload: Callable[[], None],
    ) -> None:
        self._storage = storage
        self._exten_prefix = exten_prefix
        self._features_context = features_context
        self._check_tenant = check_tenant
        self._taken_extens = taken_extens
        self._reload = reload

    # -- reads ---------------------------------------------------------------

    def list(self, tenant_uuids: list[str] | None) -> list[Switch]:
        return [
            switch
            for switch in self._storage.list()
            if tenant_uuids is None or switch.tenant_uuid in tenant_uuids
        ]

    def get(self, switch_id: int, tenant_uuids: list[str] | None) -> Switch:
        switch = self._storage.get(switch_id)
        if switch is None or (
            tenant_uuids is not None and switch.tenant_uuid not in tenant_uuids
        ):
            raise SwitchNotFound(switch_id)
        return switch

    # -- writes --------------------------------------------------------------

    def create(
        self, tenant_uuid: str, label: str, positions: list[Destination]
    ) -> Switch:
        self._check(positions)
        if not _UUID.match(tenant_uuid):
            raise InvalidSwitch(f"invalid tenant: {tenant_uuid!r}")
        with self._storage.lock():
            switch_id, exten = self._allocate()
            switch = Switch(switch_id, tenant_uuid, label, exten, list(positions))
            self._storage.save(switch)
            self._apply(lambda: self._storage.delete(switch_id))
        return switch

    def update(
        self,
        switch_id: int,
        tenant_uuids: list[str] | None,
        label: str | None,
        positions: list[Destination] | None,
    ) -> Switch:
        if positions is not None:
            self._check(positions)
        with self._storage.lock():
            switch = self.get(switch_id, tenant_uuids)
            previous = Switch(
                switch.id,
                switch.tenant_uuid,
                switch.label,
                switch.exten,
                switch.positions,
            )
            if label is not None:
                switch.label = label
            if positions is not None:
                switch.positions = list(positions)
            self._storage.save(switch)
            self._apply(lambda: self._storage.save(previous))
        return switch

    def delete(self, switch_id: int, tenant_uuids: list[str] | None) -> None:
        with self._storage.lock():
            switch = self.get(switch_id, tenant_uuids)
            self._storage.delete(switch.id)
            self._apply(lambda: self._storage.save(switch))

    # -- internals -----------------------------------------------------------

    @staticmethod
    def _check(positions: list[Destination]) -> None:
        if len(positions) != POSITIONS:
            raise InvalidSwitch(f"positions: exactly {POSITIONS} destinations required")
        for index, position in enumerate(positions, start=1):
            for name in ("action", "actionarg1", "actionarg2"):
                dialplan.check_text(getattr(position, name), f"positions[{index}]")

    def _allocate(self) -> tuple[int, str]:
        used = {switch.id for switch in self._storage.list()}
        taken = list(self._taken_extens())
        candidate = 0
        for _ in range(MAX_ATTEMPTS):
            candidate += 1
            while candidate in used:
                candidate += 1
            exten = f"{self._exten_prefix}{candidate}"
            if not any(matches(other, exten) for other in taken):
                return candidate, exten
        raise InvalidSwitch(
            f"no free code after {MAX_ATTEMPTS} attempts: "
            f"check exten_prefix {self._exten_prefix!r}"
        )

    def _write_dialplan(self) -> None:
        self._storage.write_dialplan(
            dialplan.render(
                self._storage.list(), self._features_context, self._check_tenant
            )
        )

    def _apply(self, undo: Callable[[], None]) -> None:
        """Write the dialplan and reload; on failure, ``undo`` the change."""
        try:
            self._write_dialplan()
            self._reload()
        except Exception:
            undo()
            with contextlib.suppress(Exception):
                self._write_dialplan()
            raise
