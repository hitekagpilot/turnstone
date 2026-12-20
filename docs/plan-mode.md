# Plan-Mode: Install and Activation Guide

Plan mode turns a Turnstone session into investigate-and-report mode: the agent
investigates read-only and plans before acting. While a skill named `plan-mode`
is the active skill, every **write-class tool call** (`bash`, `edit_file`,
`write_file`, `task_agent`, `spawn_*`, `notify`, ...) must reach the human
approval card regardless of tool-policy `allow`, "Approve + Always" grants, or
Smart Approvals. Read-class tools stay freely usable, and a blanket
`skip-permissions` intent remains honored as the operator's explicit opt-out.

This document covers two things:

1. Installing the enforcement **code** (the plan-mode patch).
2. Registering the **skill row** that names the skill `plan-mode`, which is what
   activates the enforcement per session.

Both are required — the skill row alone is only a prompt instruction; the
enforcement code is what makes the approval gate unbypassable.

## Instantiating in a session

Select the skill in a chat session (UI skills menu or `/skill`), or have it
autoloading for the conversation. Once active, the session log shows:

```
skill.plan_mode_active
```

and an info line:

```
Plan mode active: write-class tool calls require approval until the active
skill changes.
```

Deactivating the skill (switching to any other skill) restores normal
approval behavior for that session.

## Using plan-mode

### Turning it on and off

There are two ways to set the active skill — both reach the same `set_skill()`
call:

**1. Slash command (operator-driven):**

```
/skill plan-mode
```

**2. Model-driven** — ask the agent to *"load the plan-mode skill"*. The model
calls the `skills` tool, which routes to the same `set_skill()` call.

**To turn it off:**

```
/skill clear
```

or ask the agent to switch to any other skill. Any change of active skill ends
enforcement for that session.

### Example session

**Turn on:**

```
Operator: /skill plan-mode
Agent:    Skill set: plan-mode
          (session log: skill.plan_mode_active)
          Plan mode active: write-class tool calls require approval until the
          active skill changes.
```

Then ask something like: *"Find out why the nightly backup job is failing and
fix it."* The agent investigates read-only and reports:

> **Findings:** The backup job fails at 02:00 UTC with `rsync: exit code 12`
> — the NAS share is unmounted at that time...
>
> **Proposed plan (1 command, please approve):**
> `systemctl restart autofs && sleep 5 && /usr/local/bin/backup-nightly.sh`
>
> I won't run anything until you approve.

If the agent attempts a write-class call anyway (e.g. `bash` or `edit_file`),
the human approval card appears and nothing executes until you approve — the
gate cannot be bypassed by saved "Approve + Always" grants. Read-only tools
(file reads, search, `docker logs`) run without approval, so the investigation
phase proceeds freely.

**Turn off:**

```
Operator: /skill clear
Agent:    Skill cleared.
```

Enforcement stops immediately; the next write-class tool call follows the
session's normal approval policy.

### Name matching — a common gotcha

The skill name match is case-insensitive but otherwise exact. `Plan-Mode`
matches fine, but anything that isn't `plan-mode` (e.g. `planmode`,
`plan mode`, `plan_mode` without a skill registered under those exact names)
will not trigger enforcement. If the skill doesn't seem to engage, check the
name first.

## Part 1 — Installing the enforcement code

### Option A: fresh install from the fork (no patch step)

The fork `hitekagpilot/turnstone` already carries the plan-mode commit on
`main`. Clone it and install per the repository's normal install docs:

```bash
git clone https://github.com/hitekagpilot/turnstone.git turnstone
cd turnstone
# ... follow the repository install instructions ...
```

Verify:

```bash
python -c "from turnstone.core.session import PLAN_MODE_SKILL_NAME, PLAN_MODE_WRITE_TOOLS; print(PLAN_MODE_SKILL_NAME, len(PLAN_MODE_WRITE_TOOLS))"
# expect: plan-mode 16
```

### Option B: existing Turnstone install (built from `turnstonelabs/turnstone`)

**1. Download the patch:**

```bash
curl -sL -o plan-mode.patch \
  https://github.com/hitekagpilot/turnstone/commit/52368681.patch
```

**2. Apply it** in the target install's checkout. `git am` requires a
configured git identity:

```bash
cd /path/to/turnstone
git config user.email "you@example.com"
git config user.name "Your Name"
git am plan-mode.patch
```

If the install is pinned to an older upstream version, conflicts are possible
(upstream has modified `session_ui_base.py` since the patch was written).
Resolve with:

```bash
git apply --3way plan-mode.patch
```

**3. Verify the code took:**

```bash
python -c "from turnstone.core.session import PLAN_MODE_SKILL_NAME, PLAN_MODE_WRITE_TOOLS; print(PLAN_MODE_SKILL_NAME, len(PLAN_MODE_WRITE_TOOLS))"
# expect: plan-mode 16
```

**4. Restart the service** so the running process loads the new code
(`systemctl restart <turnstone-service>`, or rebuild/restart the container for
Docker installs).

### Manual file check (either platform)

The patch touches exactly three files:

| File | Role |
|---|---|
| `turnstone/core/session.py` | `PLAN_MODE_SKILL_NAME`, `PLAN_MODE_WRITE_TOOLS`, `_load_skills` activation, `ChatSession._plan_mode_active` flag |
| `turnstone/core/session_ui_base.py` | Approval gate: `approve_tools` never auto-drains write-class tools; Smart Approvals ineligible; blanket `skip-permissions` honored |
| `tests/test_plan_mode_approval_gate.py` | Ten tests covering the gate behavior |

After installation, run the gate tests (optional but recommended):

```bash
python -m pytest tests/test_plan_mode_approval_gate.py -q
# expect: 10 passed
```

## Part 2 — Registering the skill row

### Option 1: Console UI (recommended)

1. Open the Turnstone console and sign in with an account that has the
   `admin.skills` permission.
2. Go to **Skills** → **Create skill**.
3. Fill in:

| Field | Value |
|---|---|
| **Name** | `plan-mode` — the only hard requirement; the match is case-insensitive but must be exactly this |
| **Description** | Investigate-and-report mode: the agent investigates read-only and plans before acting. Every write-class tool call requires explicit operator approval while this skill is active. |
| **Category** | `workflow` |
| **Keywords/tags** | `planning`, `approval` |
| **Kind** | `any` (default) |

4. Save. The row gets an auto-generated ID of the form `planmode-<12-hex>`.

### Option 2: SQL (no UI access)

For a PostgreSQL install:

```sql
INSERT INTO prompt_templates (
  template_id, name, category, content, variables, org_id,
  created_by, created, updated, origin, readonly, description,
  tags, version, author, token_estimate
) VALUES (
  'planmode-000000000001',
  'plan-mode',
  'workflow',
  $skill$# Plan Mode

While this skill is active, operate in investigate-and-report mode:

1. INVESTIGATE first: read files, search the codebase, run read-only
   diagnostics. Read-class tools are always available.
2. REPORT your findings and a concrete plan before taking any action.
3. DO NOT modify anything: no file edits, no shell mutations, no
   notifications, no spawned children, no web-sourced state changes.
   Write-class tools (bash, edit_file, write_file, spawn_*, task_agent,
   notify, ...) all require explicit operator approval before they run.
4. If the task genuinely requires a write action, present the plan, name
   the exact commands or edits you would make, and ask the operator to
   approve before proceeding.

Approval is per-call: every write-class tool call reaches the operator's
approval card regardless of any auto-approve grants.$skill$,
  '[]', '',
  'operator', to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
  to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
  'manual', 0,
  'Investigate-and-report mode: the agent investigates read-only and plans before acting. Every write-class tool call requires explicit operator approval.',
  '["workflow", "planning", "approval"]',
  '1.0.0', '', 0
);
```

For SQLite (bare-metal installs), the shape is the same but the column set is
per-release; inspect with `.schema prompt_templates` first and adjust. If the
install was built from this repository's current `main`, the schema matches the
statement above.

## Verification checklist

1. Activate the skill in a session → log shows `skill.plan_mode_active`.
2. Ask for a write-class tool call (e.g. `bash`) → the human approval card
   appears.
3. If the target user has "Approve + Always" granted for a tool, a write-class
   call under `plan-mode` still must be approved individually — the gate
   cannot be bypassed by saved grants.
4. Switching the active skill to anything else restores normal behavior.

## Compatibility notes

- The patch sits on top of upstream `2628486f` (`test(recovery): wait_turn
  waits out a worker that has not started`). Upstream `babed8f1` modified
  `session_ui_base.py`; if applying to an older base, use `git apply --3way`.
- Plan-mode enforcement lives only inside the existing approval gate — it adds
  no new skill schema, tool, or mode flag. Skills, sessions, and the approval
  UI all work unchanged.
- Blanket `skip-permissions` remains honored: if the operator explicitly
  opts out of approvals entirely, plan mode defers to that choice.
