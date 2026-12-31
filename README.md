# wazo-dialplan-switch

`wazo-confd` plugin that adds a **switch with three positions** (day / night / exceptional closure) to
Wazo incalls. A phone key changes the position and its LED shows it.

Wazo requires **26.10** or later. License: GPL-3.0+.

> Status: first version, **not yet validated on a real stack**. See "Checks on a real stack".

## How it works

A *switch* has a label and **three destinations** (any destination type of an incall: user, group,
queue, IVR, voicemail, sound, hangup...). The plugin generates:

- a **code** (`exten_prefix` + the switch id, e.g. `*791`) that a phone dials to move to the next
  position, 1 → 2 → 3 → 1. The code is generated, never typed: the dialplan is global to Asterisk, so
  an id shared by all tenants keeps the codes unique.
- a **routing destination** (`routing` in the API) to give to the incall (or any destination field).
  At each call it hands the call to the destination of the current position.

| Position | Typical use | BLF LED |
|---|---|---|
| 1 (default) | Normal / day | off |
| 2 | Night | steady |
| 3 | Exceptional closure | blinking |

The LED is the BLF state of `Custom:<code>` (`NOT_INUSE` / `INUSE` / `RINGING`). Colours are chosen by the
phone, not by the plugin.

The switch is **exclusive**: if the incall has a schedule, the schedule is evaluated first. Closed schedule
= the schedule's closed destination; open schedule = the switch applies.

The current position is kept in AstDB (family `wazo-switch`, key = switch id), so it survives a
dialplan reload.

## Installation

```sh
wazo-plugind-cli install git https://github.com/mwolff44/wazo-dialplan-switch --ref main
```

It installs the plugin, enables it (`/etc/wazo-confd/conf.d/dialplan-switch.yml`), creates
`/var/lib/wazo-dialplan-switch` (owner `www-data`), links the generated
`dialplan.conf` into `/etc/asterisk/extensions_extra.d/` and restarts `wazo-confd`.

Settings (`dialplan_switch` in that file):

| Key | Default | Meaning |
|---|---|---|
| `directory` | `/var/lib/wazo-dialplan-switch` | One JSON file per switch + the generated dialplan |
| `exten_prefix` | `*79` | Prefix of the code. Must not match any feature code |
| `features_context` | `xivo-features` | Context where the code is dialed; must be included by the users' contexts |
| `check_tenant` | `true` | Only users of the switch's tenant can change its position |

## API

Base URL: `https://<host>/api/confd/1.1`. Authentication: `X-Auth-Token` (and `Wazo-Tenant`).
Full reference: `GET /api/confd/1.1/api/api.yml` once the plugin is loaded.

| Route | ACL |
|---|---|
| `GET /dialplan-switches` | `confd.dialplan_switches.read` |
| `POST /dialplan-switches` | `confd.dialplan_switches.create` |
| `GET /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.read` |
| `PUT /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.update` |
| `DELETE /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.delete` |

```sh
BASE=https://wazo.example.com/api/confd/1.1
H="X-Auth-Token: $TOKEN"

# 1. Create the switch: day = user 12, night = voicemail 3, closure = sound "closed"
curl -sk -X POST -H "$H" -H 'Content-Type: application/json' "$BASE/dialplan-switches" -d '{
  "label": "Reception",
  "positions": [
    {"type": "user", "user_id": 12},
    {"type": "voicemail", "voicemail_id": 3},
    {"type": "sound", "filename": "closed"}
  ]}'
# -> {"id": 1, "exten": "*791", "routing": {"type": "extension", "exten": "1", "context": "wazo-switch"}, ...}

# 2. Point one or more incalls to the switch (use "routing" as the destination)
curl -sk -X PUT -H "$H" -H 'Content-Type: application/json' "$BASE/incalls/7" -d '{
  "destination": {"type": "extension", "exten": "1", "context": "wazo-switch"}}'

# 3. Give a user the key: a "custom" function key with BLF on the code
curl -sk -X PUT -H "$H" -H 'Content-Type: application/json' "$BASE/users/<user_id>/funckeys/1" -d '{
  "label": "Day/Night", "blf": true,
  "destination": {"type": "custom", "exten": "*791"}}'
```

`PUT` takes an optional `label` and an optional `positions` (always the three destinations). Destinations
are validated like those of an incall. The tenant of the referenced resources is **not** checked, as for
confd's own incalls.

## Seeing the state in the Asterisk console

```
asterisk -rx "database show wazo-switch"     # position of each switch (1, 2 or 3)
asterisk -rx "core show hints" | grep Custom # state seen by the LEDs
asterisk -rx "dialplan show wazo-switch"     # generated routing
asterisk -rx "database put wazo-switch 1 2"  # force position 2 of switch 1 (does not move the LED)
```

## Limits

- The position cannot be read or changed through the API, only by dialing the code.
- A destination that disappears (deleted user...) is not detected; the call then follows what
  `forward` does for a missing target.
- Destinations containing `$` or control characters are refused (the values are written in the dialplan).
- Deleting a switch does not check the incalls that still use it.
- Groups called by their internal number cannot use a switch (planned: v2).
- The destinations of the three positions are only visible through this API, not in the incall screens.

## Checks on a real stack

The plugin was developed against the wazo-confd and xivo-dao 26.10 sources, without a Wazo stack.
Please check, in this order, and report what differs:

1. **Install** and `curl` the creation above. Then `asterisk -rx "dialplan show wazo-switch"` shows
   the three destinations and `asterisk -rx "dialplan show *791@xivo-features"` shows the code.
2. **The code is reachable from a phone.** Dial `*791` from a user: a beep, then
   `database show wazo-switch` says `2`. If the call fails with "no such extension", the
   `features_context` is not included by the user's context: tell me which context holds the user's
   feature codes (`dialplan show <user context>`).
3. **Tenant check.** If the call is refused (`tenant mismatch` in the Asterisk log), set
   `check_tenant: false`, restart `wazo-confd` and report it: `WAZO_TENANT_UUID` is not set on phone
   channels.
4. **The LED.** With the `custom` function key above, `core show hints` shows `*791@... Custom:*791`.
   Dial the code three times: off → steady → blinking → off. Note, per phone model, what you see.
5. **Template.** Is the hint also created when the key comes from a *shared* function key template?
   (It is only certain for a key in the user's own template.)
6. **Restart.** `systemctl restart asterisk`: does the LED keep its state? And does the position
   (`database show`) survive?
7. **Routing.** Call the incall in each position; try a destination of type `custom` and a queue with a
   ring time (`;` and `,` in the arguments are escaped in the dialplan).
8. **Schedule.** Add a schedule to the incall: closed → the closed destination whatever the position.
9. **Two tenants.** A user of tenant B dialing a code of tenant A must be refused.

## Development

```sh
pytest tests --ignore=tests/contract       # unit tests, no Wazo needed
scripts/contract-tests.sh                   # + HTTP tests against the real wazo-confd / xivo-dao 26.10
```

Plan and verified findings: `docs/PLAN.md`.
