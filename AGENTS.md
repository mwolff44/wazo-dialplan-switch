# AGENTS.md

Purpose: `wazo-confd` plugin adding a three-position switch (day / night / exceptional closure) to
incalls, driven by a phone key whose BLF LED shows the position. No change to the Wazo core.
License: GPL-3.0+. Version source: `wazo/plugin.yml`. Minimum Wazo version: 26.10.
Plan, verified facts (with sources) and open checks: `docs/PLAN.md` (read it before changing behaviour).

## Why it works this way

- A switch is the destination of an incall: type `extension`, context `wazo-switch`, exten = switch id
  (the `extension` destination only accepts `[0-9*#]`).
- The incall dialplan evaluates the schedule **before** the destination, so a switch only applies when
  the schedule is open. There is no "auto" mode.
- The context `wazo-switch` reads the position from AstDB and calls `Gosub(forward,s,1(action,arg1,arg2))`,
  the same call as the incall for its own destination. `action/actionarg1/actionarg2` are the `dialaction`
  columns (`Dialaction.action`, `.actionarg1`, `.actionarg2`): that is what is stored.
- The code a phone dials is generated: `exten_prefix` + id. The id is global (all tenants) because the
  dialplan is global. At creation the code is checked against every `extension` (except incall/outcall
  types) and `feature_extension` row, patterns included (`patterns.py`).
- LED = device state `Custom:<code>`: position 1 `NOT_INUSE`, 2 `INUSE`, 3 `RINGING`. confd generates the
  hint when a `custom` function key with `blf` is in the user's own template.
- Values are written in a dialplan file: `$` and control characters are refused, `,` `;` `\` are escaped.

## Layout

- `wazo_dialplan_switch/`: `storage` (JSON per switch + atomic write of `dialplan.conf`), `dialplan`
  (generator), `patterns` (Asterisk patterns), `service` (rules, rollback). These must **not import
  anything from Wazo**. `schema`, `resources`, `wiring`, `plugin` import `wazo_confd` / `xivo_dao`.
- Destinations are validated by confd's own `DestinationField` / `DestinationValidator`; confd loads
  some arguments as integers, `resources._text` turns them into text.
- `wazo/rules` creates the data directory and links `dialplan.conf` into `extensions_extra.d`.

## Tests

`pytest tests --ignore=tests/contract` needs nothing from Wazo. `scripts/contract-tests.sh` runs everything
against the real wazo-confd and xivo-dao of a release (default `wazo-26.10`); `tests/contract/conftest.py`
imports the schemas that a destination dump nests.
