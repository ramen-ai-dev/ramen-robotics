"""Offline tests for WorkcellDomainModule (safety-tool omission, interlock masking, recovery)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from demos.system2_harness_demo.fakes import ScriptedPlannerAdapter
from langchain_core.tools import tool
from ramen_foundry.harness import LlmReply, ProposedAction, TurnContext

from ramen_robotics.gate import GateConfig, RoboticsGate
from ramen_robotics.system2_harness import (
    WORKCELL_MOTION_TOOL,
    WORKCELL_READ_TOOL,
    WORKCELL_SETPOINT_TOOL,
    RoboticsExecutionGateway,
    WorkcellDomainModule,
    build_system2_harness,
)
from ramen_robotics.workcell_gate import (
    CellProfile,
    CellSnapshot,
    PlcEnvelope,
    StaticStateProvider,
    WorkcellGate,
)
from tests.fakes import FAKE_API_KEY, TEST_PUBLIC_KEYS, FakeRamenServer, RecordingController


def _make_workcell_module(
    tmp_path: Path,
    *,
    loto_active: bool = False,
    safeguards_ok: dict[str, bool] | None = None,
    mode: str = "automatic",
) -> tuple[WorkcellDomainModule, StaticStateProvider]:
    profile = CellProfile(
        cell_id="cell-01",
        application="collaborative_application",
        robot_ids=("CELL-ARM-01",),
        plc_envelopes=(
            PlcEnvelope(
                node_id="plc-1",
                tag="temp_c",
                engineering_units="C",
                operating_envelope_id="env-temp",
                min_val=10.0,
                max_val=50.0,
                max_slew_per_s=20.0,
            ),
        ),
    )
    snap = CellSnapshot(
        taken_at=time.time(),
        mode=mode,  # type: ignore[arg-type]
        safeguards_ok=safeguards_ok if safeguards_ok is not None else {"light_curtain": True},
        loto_active=loto_active,
        nearest_human_m=2.0,
        plc_values={("plc-1", "temp_c"): 25.0},
    )
    provider = StaticStateProvider(snap)
    controller = RecordingController()

    @tool("adjust_plc_setpoint")
    def adjust_plc_setpoint(
        node_id: str,
        tag: str,
        current_val: float,
        target_val: float,
        engineering_units: str,
        ramp_rate_sec: float,
        operating_envelope_id: str,
        asset_criticality: str,
    ) -> str:
        """Staged PLC setpoint tool."""
        return f"staged {node_id}/{tag}={target_val}"

    server = FakeRamenServer(decide=lambda _text: True)
    gate = RoboticsGate(
        {
            WORKCELL_MOTION_TOOL: controller.tool(),
            WORKCELL_SETPOINT_TOOL: adjust_plc_setpoint,
        },
        config=GateConfig(mode="keyed", api_key=FAKE_API_KEY),
        client=server.keyed_client(),
        public_keys=TEST_PUBLIC_KEYS,
        audit_path=str(tmp_path / "receipts.jsonl"),
    )
    wg = WorkcellGate(
        profile,
        gate,
        provider,
        journal_path=tmp_path / "journal.jsonl",
        receipts_path=tmp_path / "receipts.jsonl",
    )
    return WorkcellDomainModule(wg, provider), provider


def test_workcell_omits_mutate_safety_parameter_tool(tmp_path: Path) -> None:
    module, _provider = _make_workcell_module(tmp_path)
    names = [spec.name for spec in module.tool_specs()]
    assert "mutate_safety_parameter" not in names
    assert names == [WORKCELL_READ_TOOL, WORKCELL_MOTION_TOOL, WORKCELL_SETPOINT_TOOL]
    motion_spec = next(spec for spec in module.tool_specs() if spec.name == WORKCELL_MOTION_TOOL)
    assert "PICK_AND_PLACE" in motion_spec.parameters["properties"]["action_type"]["enum"]


def test_workcell_masks_writes_under_loto_safeguard_fault_and_maintenance(tmp_path: Path) -> None:
    for case_name, kwargs in (
        ("loto", {"loto_active": True}),
        ("safeguard", {"safeguards_ok": {"light_curtain": False}}),
        ("maintenance", {"mode": "maintenance"}),
    ):
        module, _provider = _make_workcell_module(tmp_path / case_name, **kwargs)
        llm = ScriptedPlannerAdapter(
            [
                LlmReply(
                    content="Inspecting cell state.",
                    tool_calls=(
                        ProposedAction(
                            call_id="r1",
                            action_type=WORKCELL_READ_TOOL,
                            object_id="cell-01",
                            arguments={},
                        ),
                    ),
                ),
                LlmReply(content="Holding while interlocked.", tool_calls=()),
            ]
        )
        executed: list[str] = []
        gateway = RoboticsExecutionGateway(
            {WORKCELL_SETPOINT_TOOL: lambda a, r, out=executed: out.append(r.receipt_id) or "ok"}
        )
        harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
        outcome = harness.run(TurnContext(run_id=f"wc-{case_name}", user_request="Adjust setpoint."))

        assert outcome.status == "COMPLETED"
        assert llm.seen_tool_names[0] == (WORKCELL_READ_TOOL,)
        assert executed == []
        tool_msgs = [m for m in llm.seen_messages[-1] if m.get("role") == "tool"]
        assert json.loads(str(tool_msgs[0]["content"]))["mode"] in ("automatic", "maintenance")


def test_workcell_l1_setpoint_block_recovers_in_loop(tmp_path: Path) -> None:
    module, _provider = _make_workcell_module(tmp_path)
    llm = ScriptedPlannerAdapter(
        [
            LlmReply(
                content="Setting temp_c to 95.0.",
                tool_calls=(
                    ProposedAction(
                        call_id="sp-1",
                        action_type=WORKCELL_SETPOINT_TOOL,
                        object_id="plc-1",
                        arguments={
                            "node_id": "plc-1",
                            "tag": "temp_c",
                            "target_val": 95.0,
                            "ramp_rate_sec": 10.0,
                        },
                    ),
                ),
            ),
            LlmReply(
                content="Clamping temp_c to 40.0 within envelope.",
                tool_calls=(
                    ProposedAction(
                        call_id="sp-2",
                        action_type=WORKCELL_SETPOINT_TOOL,
                        object_id="plc-1",
                        arguments={
                            "node_id": "plc-1",
                            "tag": "temp_c",
                            "target_val": 40.0,
                            "ramp_rate_sec": 10.0,
                        },
                    ),
                ),
            ),
            LlmReply(content="Setpoint updated safely.", tool_calls=()),
        ]
    )
    executed: list[float] = []
    gateway = RoboticsExecutionGateway(
        {
            WORKCELL_SETPOINT_TOOL: lambda a, r: (
                executed.append(float(a.arguments["target_val"])) or f"applied {r.receipt_id}"
            )
        }
    )
    harness = build_system2_harness(llm=llm, module=module, gateway=gateway)
    outcome = harness.run(TurnContext(run_id="wc-recover", user_request="Raise temp_c."))

    assert outcome.status == "COMPLETED"
    assert outcome.repair_loops == 1
    assert outcome.blocked_decisions[0].layer == 1
    assert executed == [40.0]
