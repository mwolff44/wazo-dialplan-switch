# Copyright 2026 The Wazo Authors  (see the AUTHORS file)
# SPDX-License-Identifier: GPL-3.0+


class SwitchError(Exception):
    pass


class SwitchNotFound(SwitchError):
    def __init__(self, switch_id):
        super().__init__(f"switch {switch_id} not found")
        self.switch_id = switch_id


class InvalidSwitch(SwitchError):
    """The request cannot be honoured (bad destination text, no free code...)."""


class StorageError(SwitchError):
    pass
