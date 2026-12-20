"""Plan-mode approval gate: write-class tool calls must reach the human card.

A skill named ``plan-mode`` (matching ``PLAN_MODE_SKILL_NAME``, case-insensitive)
turns the session into investigate-and-report mode: when the active skill is
active, every write-class tool call (bash, edit_file, write_file, ...) must
reach the human approval card. The automatic drain paths — an ``allow`` tool
policy, ``auto_approve_tools`` / "Approve + Always" grants, Smart Approvals —
keep write-class calls pending. Read-class calls keep their automatic paths:
plan mode is investigate-and-report, and the model can still read everything
it needs to produce a plan. Blanket skip-permissions is honored: the operator
set that flag explicitly.
"""

from __future__ import annotations

import queue
from unittest.mock import MagicMock, patch

import pytest

from turnstone.core.session import PLAN_MODE_SKILL_NAME, PLAN_MODE_WRITE_TOOLS
from turnstone.core.session_ui_base import AutoApproveReason, _item_is_write
from turnstone.server import WebUI
from tests.conftest import resolve_when_pending


@pytest.fixture(autouse=True)
def _global_queue():
    WebUI._global_queue = queue.Queue()
    yield
    WebUI._global_queue = None


def _item(func_name: str, call_id: str = "c1") -> dict:
    return {
        "call_id": call_id,
        "header": f"Tool: {func_name}",
        "preview": "",
        "func_name": func_name,
        "approval_label": func_name,
        "needs_approval": True,
    }


def _ui(*, plan_mode: bool = False, auto_approve_tools: list[str] | None = None) -> WebUI:
    ui = WebUI(ws_id="ws-plan")
    ui._plan_mode_active = plan_mode
    if auto_approve_tools:
        ui.auto_approve_tools = set(auto_approve_tools)
    return ui


def _approvals(ui: WebUI) -> list[dict]:
    return list(ui.serialize_recent_auto_approvals())


def _approve(ui: WebUI, items: list[dict], *, resolve: bool = False) -> tuple[bool, object]:
    """Run the gate. ``resolve`` controls the card's human decision:
    False approves it (default; a write reaching the card gets approved),
    True denies it."""
    timer = None
    if resolve:
        timer = resolve_when_pending(ui, True)
        timer.start()
    try:
        with patch("turnstone.core.storage._registry.get_storage", return_value=MagicMock()):
            return ui.approve_tools(items)
    finally:
        if timer is not None:
            timer.cancel()


# -- session-side flag ----------------------------------------------------------


def test_plan_mode_skill_name_constant_matches_normalization() -> None:
    assert PLAN_MODE_SKILL_NAME == PLAN_MODE_SKILL_NAME.lower()


def test_write_tools_set_names_expected_tools() -> None:
    assert "edit_file" in PLAN_MODE_WRITE_TOOLS
    assert "write_file" in PLAN_MODE_WRITE_TOOLS
    assert "bash" in PLAN_MODE_WRITE_TOOLS
    assert "read_file" not in PLAN_MODE_WRITE_TOOLS
    assert "search" not in PLAN_MODE_WRITE_TOOLS


def test_item_is_write_predicate() -> None:
    assert _item_is_write({"func_name": "bash"}, True)
    assert _item_is_write({"func_name": "edit_file"}, True)
    assert not _item_is_write({"func_name": "read_file"}, True)
    assert not _item_is_write({"func_name": "bash"}, False)


# -- auto-approve-tools drain (decision surface) ------------------------------


def test_auto_approve_tools_drains_read_only_under_plan_mode() -> None:
    ui = _ui(plan_mode=True, auto_approve_tools=["read_file", "edit_file"])
    items = [_item("read_file", "r1"), _item("edit_file", "w1")]

    # resolve=True: the write reaches the card and the (auto) prompt approves it.
    _approve(ui, items, resolve=True)

    reasons = {e["func_name"]: e.get("auto_approve_reason") for e in _approvals(ui)}
    assert reasons.get("read_file") == AutoApproveReason.AUTO_APPROVE_TOOLS
    assert "edit_file" not in reasons, "write-class must reach the card, not drain"


def test_auto_approve_tools_drains_read_without_plan_mode() -> None:
    ui = _ui(plan_mode=False, auto_approve_tools=["read_file"])
    items = [_item("read_file", "r1")]

    _approve(ui, items, resolve=True)

    reasons = {e["func_name"]: e.get("auto_approve_reason") for e in _approvals(ui)}
    assert reasons.get("read_file") == AutoApproveReason.AUTO_APPROVE_TOOLS


def test_write_class_never_drains_under_auto_approve_tools() -> None:
    ui = _ui(plan_mode=True, auto_approve_tools=["edit_file"])
    items = [_item("edit_file", "w1")]

    _approve(ui, items, resolve=True)

    assert not any(
        e.get("auto_approve_reason") for e in _approvals(ui)
    ), "write-class must reach the human card even with auto_approve_tools"


# -- policy allow --------------------------------------------------------------


def test_policy_allow_never_drains_write_class_under_plan_mode() -> None:
    ui = _ui(plan_mode=True)
    items = [_item("bash", "w1")]

    with patch(
        "turnstone.core.policy.evaluate_loaded_tool_policies",
        return_value={"bash": "allow"},
    ):
        _approve(ui, items, resolve=True)

    assert not any(
        e.get("auto_approve_reason") == AutoApproveReason.POLICY for e in _approvals(ui)
    )


def test_policy_allow_drains_read_class_under_plan_mode() -> None:
    ui = _ui(plan_mode=True)
    items = [_item("read_file", "r1")]

    with patch(
        "turnstone.core.policy.evaluate_loaded_tool_policies",
        return_value={"read_file": "allow"},
    ):
        _approve(ui, items, resolve=False)

    reasons = {e["func_name"]: e.get("auto_approve_reason") for e in _approvals(ui)}
    assert reasons.get("read_file") == AutoApproveReason.POLICY


# -- no plan mode: existing behavior intact ------------------------------------


def test_no_plan_mode_auto_approves_when_granted() -> None:
    ui = _ui(plan_mode=False, auto_approve_tools=["bash"])
    items = [_item("bash", "b1")]

    _approve(ui, items, resolve=False)

    reasons = {e["func_name"]: e.get("auto_approve_reason") for e in _approvals(ui)}
    assert reasons.get("bash") == AutoApproveReason.AUTO_APPROVE_TOOLS


def test_no_plan_mode_policy_allow_drains() -> None:
    ui = _ui(plan_mode=False)
    items = [_item("bash", "b1")]

    with patch(
        "turnstone.core.policy.evaluate_loaded_tool_policies",
        return_value={"bash": "allow"},
    ):
        # An allow policy drains it without a card.
        _approve(ui, items, resolve=False)

    reasons = {e["func_name"]: e.get("auto_approve_reason") for e in _approvals(ui)}
    assert reasons.get("bash") == AutoApproveReason.POLICY