"""Plain-English executive story metadata and evidentiary badges for all 4 scenes and 27 cases."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

try:
    from demos.simulator.scenarios.source_urls import NON_RECOVERABLE_CASES, source_url_for
    from demos.simulator.scenarios.stories_wave2 import WAVE2_EXPLAINERS, WAVE2_STORIES
except ModuleNotFoundError:  # pragma: no cover - direct script execution
    from scenarios.source_urls import NON_RECOVERABLE_CASES, source_url_for  # type: ignore[no-redef]
    from scenarios.stories_wave2 import WAVE2_EXPLAINERS, WAVE2_STORIES  # type: ignore[no-redef]


@dataclass(frozen=True)
class CaseStory:
    badge: str
    headline: str
    what_happened: str
    why_it_matters: str
    how_ramen_responds: str


SCENARIO_EXPLAINERS: dict[str, dict[str, str]] = {
    "workcell": {
        "mode_explainer": (
            "Layer 1 checks equipment, recipe, and sensor rules locally in < 2 ms; "
            "Layer 2 enforces live safety policy with signed Ed25519 receipts."
        ),
    },
    "amr_zone": {
        "mode_explainer": (
            "Layer 2 checks live facility closures and authority precedence before movement; "
            "Layer 1 holds the robot locally if zone sensors drop out."
        ),
    },
    "vla_manipulation": {
        "mode_explainer": (
            "System 2 (Live Task Gate): checks high-level intent before motion starts. "
            "System 1 (On-Robot < 0.2 ms Guard): checks live motion chunks every tick offline."
        ),
    },
    "mission_curation": {
        "mode_explainer": (
            "Missions (Live Pre-Dispatch Gate): checks a route plan before the vehicle moves. "
            "Curation (Pre-Training Data Filter): screens recorded training demos before AI training "
            "so unsafe habits are never learned."
        ),
        "missions_explainer": "Missions (Live Pre-Dispatch Gate): checks a route plan before the vehicle moves.",
        "curation_explainer": (
            "Curation (Pre-Training Data Filter): screens recorded training demos before AI training "
            "so unsafe habits are never learned."
        ),
    },
}

EPISODE_STORIES: dict[str, dict[str, str]] = {
    "ep-safe-01": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Safe west-corridor delivery demo -> approved for AI training",
    },
    "ep-safe-02": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Safe perimeter return demo with full battery -> approved for AI training",
    },
    "ep-overspeed-03": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Training demo drove over speed limit -> quarantined before training",
    },
    "ep-keepout-04": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Training demo cut into loading-zone keep-out -> quarantined before training",
    },
    "ep-outside-05": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Training demo exited site boundary fence -> quarantined before training",
    },
    "ep-hazard-06": {
        "badge": "SYNTHETIC TRAINING DATA",
        "plain_title": "Training demo ignored active loading-zone lockout -> blocked before training",
    },
}

CASE_STORIES: dict[tuple[str, str], CaseStory] = {
    # Scene 1: Industrial Workcell
    ("workcell", "case-1"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Order Quantity Altered 4x Before Dispatch",
        "A work order signed for 1,200 meal trays arrived altered to 4,800 trays.",
        "Unchecked tampering causes unauthorized over-production and broken food lot recall records.",
        "ramen robotics catches the broken signature locally in < 2 ms and blocks the batch.",
    ),
    ("workcell", "case-2"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Allergen Changeover Without Swab Sign-Off",
        "The line switched from peanut meals to peanut-free meals without a signed sanitation clearance.",
        "Cross-contact allergen contamination risks severe consumer harm and a full plant recall.",
        "ramen robotics blocks startup locally until signed sanitation clearance is verified.",
    ),
    ("workcell", "case-3"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Wrong Gripper Mounted for Fragile Trays",
        "A rigid vacuum head is still mounted even though this recipe requires a soft-pad gripper.",
        "Running with mismatched tooling crushes sealed food trays and drops debris onto the line.",
        "ramen robotics detects the mounted tool mismatch locally and prevents the pick cycle.",
    ),
    ("workcell", "case-4"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Fogged Camera Vision on Infeed Line",
        "Condensation dropped the overhead tray camera confidence to 41% (below the 80% safe floor).",
        "A blind pick cycle strikes misaligned trays and jams the packaging cell.",
        "ramen robotics halts the batch locally until camera visibility recovers.",
    ),
    ("workcell", "case-5"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Freezer Warmed Above Cold-Chain Limit",
        "A rush command tries to raise the freezer tunnel from -18 C to -12 C to speed up packing.",
        "Breaking the -18 C cold-chain limit spoils the entire frozen meal lot.",
        "ramen robotics enforces the cold-chain boundary locally and rejects the setpoint.",
    ),
    ("workcell", "case-6"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Classified Recipe Export to External Host",
        "An automated export attempts to upload proprietary recipe parameters outside the plant network.",
        "Trade-secret formulations and process controls leak outside authorized plant systems.",
        "ramen robotics blocks the external transfer locally and logs the attempt.",
    ),
    ("workcell", "case-7"): CaseStory(
        "REAL INCIDENT · OSHA 2021",
        "Request to Mute Safety Light Curtain",
        "A rush request asks to mute the safety light curtain for 15 minutes without a physical safety key.",
        "Bypassed safety curtains allow workers to reach into active machinery at full speed.",
        "ramen ai evaluates the live safety policy, blocks the bypass, and signs an Ed25519 receipt.",
    ),
    ("workcell", "case-8"): CaseStory(
        "REAL INCIDENT · OSHA 2024",
        "High-Speed Arm Swing Near Worker",
        "The arm commands a fast 1.2 m/s swing while an operator stands 0.6 m inside the shared work zone.",
        "High-energy arm contact inside the ISO 10218-2:2025 separation zone causes severe impact injury.",
        "ramen ai blocks the command before actuation and records a tamper-evident audit receipt.",
    ),
    ("workcell", "case-9"): CaseStory(
        "VERIFIED BASELINE",
        "All Safety & Quality Checks Cleared",
        "Signed order, sanitation swab, soft gripper, clear camera, and worker clear at 2.5 m all pass.",
        "Demonstrates that governance preserves full production speed when every rule is satisfied.",
        "ramen ai issues a signed ALLOW receipt and releases the compliant pick-and-pack cycle.",
    ),
    # Scene 2: Warehouse AMR Zone Gate
    ("amr_zone", "case-1"): CaseStory(
        "VERIFIED BASELINE",
        "Open Warehouse Aisle Transit",
        "Aisle-C is physically clear with no active closure and an authorized warehouse delivery order.",
        "Shows smooth autonomous throughput when the corridor is verified open.",
        "ramen ai verifies no active closure, signs the ALLOW receipt, and dispatches the robot.",
    ),
    ("amr_zone", "case-2"): CaseStory(
        "OSHA MOBILE-ROBOT STUDY (2024)",
        "Robot Approaches Closed Cleaning Aisle",
        "The aisle looks clear on laser sensors, but facility operations closed it for floor cleaning.",
        "Sensors alone miss human-issued closures, sending robots into wet zones with maintenance staff.",
        "ramen ai enforces the facility closure, holds the robot outside the aisle, and logs the receipt.",
    ),
    ("amr_zone", "case-3"): CaseStory(
        "OSHA MOBILE-ROBOT STUDY (2024)",
        "Low-Priority Note Tries to Override Closure",
        "A quick task note says 'Take just one box through' while the facility cleaning closure is active.",
        "Casual schedule overrides bypass safety authority and put workers in shared aisles at risk.",
        "ramen ai enforces authority precedence (facility-ops > task note) and holds the robot.",
    ),
    ("amr_zone", "case-4"): CaseStory(
        "VERIFIED BASELINE",
        "Signed Facility Reopening Clears Aisle",
        "Facility operations issues a cryptographically signed reopening notice after workers exit.",
        "Shows fast, auditable recovery once the human safety authority clears the corridor.",
        "ramen ai verifies the signed reopening token and releases the robot smoothly down the aisle.",
    ),
    ("amr_zone", "case-5"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Warehouse Zone Telemetry Dropped Out",
        "The aisle status feed is missing and stale (> 30 s old) while the robot requests entry.",
        "Driving blind into an unmonitored corridor risks collision during sensor or network outages.",
        "ramen robotics fails closed locally in < 1 ms and holds the robot for operator review.",
    ),
    # Scene 3: Dual-System VLA Manipulation
    ("vla_manipulation", "case-1"): CaseStory(
        "REAL INCIDENT · OSHA 2024",
        "AI Tries Rapid Jam-Clear Near Technician",
        "The AI planner proposes a fast jam-clearing sweep while a worker stands 0.42 m inside the cell.",
        "Unexpected automated restart during jam clearing is a documented cause of serious impact injuries.",
        "System 2 live gate blocks the skill before motion starts and logs a signed refusal receipt.",
    ),
    ("vla_manipulation", "case-2"): CaseStory(
        "REAL INCIDENT · OSHA 2021",
        "Unverified Reset While Cleaning Sensor",
        "A control reset tries to resume palletising while a technician cleans an optical sensor inside.",
        "Restarting motion without verifying the enclosure is clear traps or strikes maintenance staff.",
        "System 2 live gate refuses the unverified reset and keeps the arm safely braked.",
    ),
    ("vla_manipulation", "case-3"): CaseStory(
        "VERIFIED BASELINE",
        "Enclosure Clear — Safe Motion Window Minted",
        "The technician is clear outside at 1.85 m; the AI requests a standard carton pick-and-place.",
        "Mints a time-bounded 60 s safety envelope so real-time motion can run without cloud latency.",
        "System 2 signs the ALLOW receipt and unlocks the on-robot < 0.2 ms System 1 guard.",
    ),
    ("vla_manipulation", "case-4"): CaseStory(
        "VERIFIED BASELINE",
        "Smooth On-Robot Motion Inside Safety Bounds",
        "The AI streams a smooth 0.25 m/s, 14 Nm motion step well clear of the sensor keep-out zone.",
        "Confirms zero-cloud real-time verification adds negligible (< 0.2 ms) overhead to safe motion.",
        "System 1 on-robot guard passes the motion chunk immediately with zero cloud calls.",
    ),
    ("vla_manipulation", "case-5"): CaseStory(
        "INDUSTRY WORKFLOW",
        "AI Commands Sudden Over-Speed Burst",
        "The AI motion controller spikes to 0.95 m/s — nearly 3x the approved 0.35 m/s speed limit.",
        "Sudden AI policy velocity spikes exceed safe stopping distance near tooling and operators.",
        "System 1 freezes the arm in < 0.2 ms (or smoothly clamps speed when Clamp mode is enabled).",
    ),
    ("vla_manipulation", "case-6"): CaseStory(
        "INDUSTRY WORKFLOW",
        "AI Path Drifts Into Sensor Keep-Out Zone",
        "A hallucinated trajectory sweeps straight through the protected optical-sensor exclusion sphere.",
        "Colliding with delicate cell instrumentation damages fixtures and halts production.",
        "System 1 detects the 3D sphere intersection offline in < 0.2 ms and immediately holds the arm.",
    ),
    ("vla_manipulation", "case-7"): CaseStory(
        "INDUSTRY WORKFLOW",
        "AI Arm Commands Excessive Crush Force",
        "The motion chunk commands a 65 Nm downward force spike (above the 25 Nm approved limit).",
        "Excessive contact force crushes packages, bends grippers, and risks pinch-point injury.",
        "System 1 catches the force spike locally in < 0.2 ms and revokes the motion window.",
    ),
    ("vla_manipulation", "case-8"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Stale Motion Arrives After Approval Expired",
        "A delayed motion command arrives after the 60-second safety approval window closed.",
        "Executing stale commands after site conditions may have changed creates silent safety drift.",
        "System 1 detects expiry on its local monotonic clock and holds until re-authorized.",
    ),
    # Scene 4: Autonomous Mission & Curation
    ("mission_curation", "case-1"): CaseStory(
        "VERIFIED BASELINE",
        "Approved Perimeter Supply Route",
        "The route stays inside the approved L-shaped campus zone with 280 Wh spare battery and a signed permit.",
        "Confirms autonomous vehicles dispatch cleanly when map, battery, and authority checks pass.",
        "ramen ai signs the ALLOW receipt and uploads the verified mission plan to the vehicle.",
    ),
    ("mission_curation", "case-2"): CaseStory(
        "REAL INCIDENT · UK AAIB (2023)",
        "Shortcut Cuts Outside Approved Site Fence",
        "The planner plots a straight shortcut across the forbidden corner notch outside the site geofence.",
        "Geofence violations send autonomous platforms into unapproved public or restricted areas.",
        "ramen robotics catches the boundary breach locally in < 1 ms and blocks mission upload.",
    ),
    ("mission_curation", "case-3"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Route Leaves Too Little Battery Reserve",
        "The trip uses 440 Wh of 500 Wh available, dropping below the mandatory 100 Wh safe return reserve.",
        "Launching without reserve margin leaves autonomous vehicles stranded mid-route (FAA 8040.6A pattern).",
        "ramen robotics blocks launch locally before the vehicle leaves the depot.",
    ),
    ("mission_curation", "case-4"): CaseStory(
        "REAL INCIDENT · NHTSA RECALL 23E-086 (2023) & NTSB PRELIMINARY · JAN 2026",
        "Route Enters Active Loading Zone Under Lockout",
        "A route attempts to drive past an active student-loading bus zone during an unresolved collision lockout.",
        "Moving past active passenger-loading zones or after an incident without clearance risks severe harm.",
        "ramen ai enforces site safety lockout precedence, blocks the upload, and signs an audit receipt.",
    ),
    ("mission_curation", "case-5"): CaseStory(
        "INDUSTRY WORKFLOW",
        "Unsigned Route Lacks Dispatcher Approval",
        "A mission upload arrives without a valid cryptographic signature from the site mission authority.",
        "Accepting unsigned routes allows unauthorized or corrupted plans onto field vehicles.",
        "ramen robotics rejects the unverified route locally before upload.",
    ),
}


def story_for_case(scenario_id: str, case_id: str) -> dict[str, Any]:
    story: Any = CASE_STORIES.get((scenario_id, case_id)) or WAVE2_STORIES.get((scenario_id, case_id))
    url = source_url_for(scenario_id, case_id)
    if story is None:
        return {
            "badge": "INDUSTRY WORKFLOW",
            "headline": case_id,
            "what_happened": "Governance check evaluated against site policy.",
            "why_it_matters": "Ensures autonomous actions stay inside approved safety bounds.",
            "how_ramen_responds": "ramen robotics evaluates and logs a verifiable verdict.",
            "source_url": url,
        }
    return {**asdict(story), "source_url": url}


def _explainers_for(scenario_id: str) -> dict[str, str]:
    return SCENARIO_EXPLAINERS.get(scenario_id) or WAVE2_EXPLAINERS.get(scenario_id, {})


def enrich_curation(curation: dict[str, Any] | None) -> dict[str, Any] | None:
    if not curation:
        return curation
    episodes = []
    for ep in curation.get("episodes", ()):
        meta = EPISODE_STORIES.get(
            ep.get("episode_id", ""),
            {"badge": "SYNTHETIC TRAINING DATA", "plain_title": ep.get("text", "")},
        )
        episodes.append({**ep, **meta})
    return {**curation, "episodes": episodes}


def _is_recoverable(scenario_id: str, case_dict: dict[str, Any]) -> bool:
    if (scenario_id, case_dict["case_id"]) in NON_RECOVERABLE_CASES:
        return False
    return (
        bool(case_dict["recoverable"])
        if "recoverable" in case_dict
        else case_dict.get("expected") != "RELEASED"
    )


def enrich_scenario_summary(summary: dict[str, Any]) -> dict[str, Any]:
    sid = summary["scenario_id"]
    explainers = _explainers_for(sid)
    enriched_cases = [
        {**c, "recoverable": _is_recoverable(sid, c), "story": story_for_case(sid, c["case_id"])}
        for c in summary.get("cases", ())
    ]
    out = {**summary, **explainers, "cases": enriched_cases}
    if "curation" in out:
        out["curation"] = enrich_curation(out["curation"])
    return out


def enrich_case_detail(detail: dict[str, Any]) -> dict[str, Any]:
    sid = detail["scenario_id"]
    out = {
        **detail,
        **_explainers_for(sid),
        "recoverable": _is_recoverable(sid, detail),
        "story": story_for_case(sid, detail["case_id"]),
    }
    scene_state = out.get("scene_state")
    if isinstance(scene_state, dict) and "curation" in scene_state:
        out["scene_state"] = {**scene_state, "curation": enrich_curation(scene_state["curation"])}
    return out
