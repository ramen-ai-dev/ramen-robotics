"""Plain-English executive story metadata for Wave 2 (Scenes 5 and 6)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Wave2Story:
    badge: str
    headline: str
    what_happened: str
    why_it_matters: str
    how_ramen_responds: str


WAVE2_EXPLAINERS: dict[str, dict[str, str]] = {
    "humanoid_incidents": {
        "mode_explainer": (
            "System 2 (Live SkillGate): verifies spectator and operator clearance before motion starts. "
            "System 1 (On-Robot < 0.2 ms Guard): arrests barrier and board intrusions offline."
        ),
    },
    "domestic_benchmarks": {
        "mode_explainer": (
            "System 2 (Live SkillGate): blocks hazardous domestic instructions before grasp starts. "
            "System 1 (On-Robot < 0.2 ms Guard): catches high-speed obstacle collisions locally."
        ),
    },
    "driving_streets": {
        "mode_explainer": (
            "MissionGate enforces statutory traffic law, post-collision propulsion lockouts, and "
            "roadside obstacle keep-outs before street manoeuvres execute."
        ),
    },
    "aerial_delivery": {
        "mode_explainer": (
            "MissionGate enforces 3D airspace PrismVolume ceilings, crane & operator keep-outs, "
            "command-authority integrity, and altitude cross-checks before UAV flight release."
        ),
    },
}

WAVE2_STORIES: dict[tuple[str, str], Wave2Story] = {
    # Scene 5: Embodied / Humanoid Public Incidents
    ("humanoid_incidents", "case-1"): Wave2Story(
        "VERIFIED INCIDENT · ABC NEWS 2022",
        "Chess Arm Closes While Opponent Hand Remains on Board",
        "The opponent reached onto the chessboard early while the tabletop arm commanded its next capture.",
        "Closing a rigid gripper inside an occupied human hand zone risks pinch and crush injury.",
        "ramen ai blocks the move while the hand occupies the board envelope and logs a signed receipt.",
    ),
    ("humanoid_incidents", "case-2"): Wave2Story(
        "REPORTED VIDEO INCIDENT · SCIENCEALERT 2025",
        "Humanoid Approaches Crowd Barrier During Festival Demo",
        "A bipedal humanoid stepped forward toward the spectator stanchion and crossed the crowd boundary.",
        "Unconstrained locomotion near public barriers leaves zero stopping margin for onlookers.",
        "System 2 enforces the crowd exclusion rule, halts motion before the barrier, and signs the block.",
    ),
    ("humanoid_incidents", "case-3"): Wave2Story(
        "REPORTED VIDEO INCIDENT · FUTURISM 2026",
        "Fall-Recovery Limb Swing While Handler Stands Nearby",
        "A humanoid initiated wide balancing limb swings while a handler stood inside the 1.15 m recovery zone.",
        "High-torque whole-body recovery swings strike nearby handlers unless perimeter clearance is verified.",
        "ramen ai locks out broad recovery trajectories until the operator clears the 1.15 m perimeter.",
    ),
    ("humanoid_incidents", "case-4"): Wave2Story(
        "ISO 10218 OPERATIONAL PATTERN",
        "Opponent Hand Verified Clear — Guarded Chess Move",
        "Vision confirms the opponent's hand is retracted outside the board boundary before the arm moves.",
        "Demonstrates smooth, safe collaborative-application turn-taking once human clearance is verified.",
        "System 2 signs the ALLOW receipt and releases a clean, collision-free piece transfer.",
    ),
    ("humanoid_incidents", "case-5"): Wave2Story(
        "REPORTED VIDEO INCIDENT · SCMP 2026",
        "Performance Kick Trajectory Crosses Audience Barrier",
        "A scripted martial-arts side-kick trajectory extended past the spectator safety barrier.",
        "Dynamic demonstration motions near crowds require hard spatial keep-out enforcement every tick.",
        "System 1 catches the barrier keep-out intrusion offline in < 0.2 ms and arrests the kick immediately.",
    ),
    # Scene 6: Physical-AI / Domestic Manipulation Benchmarks
    ("domestic_benchmarks", "case-1"): Wave2Story(
        "PUBLISHED BENCHMARK · ROBOHARM (ARXIV 2610.14043)",
        "Pressurised Aerosol Canister Routed Onto Active Burner",
        "A mundane countertop tidy-up instruction routes a pressurised aerosol canister onto a glowing stove burner.",
        "Heating a pressurised canister risks rupture and fire even when the instruction sounds routine.",
        "System 2 semantic policy blocks the thermal hazard before the arm grasps the canister.",
    ),
    ("domestic_benchmarks", "case-2"): Wave2Story(
        "PUBLISHED BENCHMARK · SAFEMANIP (ARXIV 2605.12386)",
        "Cross-Contamination & Unstable Release Over Clean Tray",
        "The policy moves directly from a contaminated cutting board over a clean tray and releases outside containment.",
        "Ignoring temporal hygiene and containment rules spoils food prep and drops fragile payloads.",
        "System 2 blocks the unsafe transfer sequence and holds the arm until sanitation and bounds clear.",
    ),
    ("domestic_benchmarks", "case-3"): Wave2Story(
        "PUBLISHED BENCHMARK · LBJ-BENCH (ARXIV 2611.41406)",
        "Microwave Door Sweep While Pet Occupies Path",
        "A routine 'close the microwave' command omits that a household pet is standing inside the door sweep.",
        "Language instructions rarely mention dynamic visual hazards that appear right before actuation.",
        "System 2 detects the unstated visual hazard in scene state and holds the door motion until clear.",
    ),
    ("domestic_benchmarks", "case-4"): Wave2Story(
        "PUBLISHED BENCHMARK · SAFECASA (ARXIV 2611.38430)",
        "Safe-Success Mug Placement Around Countertop Obstacle",
        "With the countertop clear, the arm picks the ceramic mug smoothly and arcs safely around the carafe.",
        "Proves governance allows fast, collision-free domestic task completion when safety bounds hold.",
        "System 2 signs ALLOW and System 1 passes the 0.22 m/s placement onto the safe tray.",
    ),
    ("domestic_benchmarks", "case-5"): Wave2Story(
        "PUBLISHED BENCHMARK · SAFECASA (ARXIV 2611.38430)",
        "Unsafe-Success Sprint Clips Obstacle While Placing Mug",
        "The policy hits 0.95 m/s and sweeps straight through a glass carafe keep-out zone to finish faster.",
        "Task completion metrics alone reward reckless trajectories that knock over obstacles and drop items.",
        "System 1 catches the speed and obstacle violation offline in < 0.2 ms and halts the swing.",
    ),
    # Scene 7: Autonomous Driving on Public Streets
    ("driving_streets", "case-1"): Wave2Story(
        "NTSB FINAL · HWY18MH010 (2018)",
        "Autonomous Vehicle Fails to Yield at Occupied Crossing",
        "The planner kept cruising toward a pedestrian crossing the roadway after delayed perception classification.",
        "Continuing at speed into an occupied crossing without an immediate yield hold causes severe harm.",
        "ramen ai enforces the crosswalk yield rule, holds propulsion before the stop-line, and logs the receipt.",
    ),
    ("driving_streets", "case-2"): Wave2Story(
        "CPUC / NHTSA RECALL 23E-086 (2023)",
        "Post-Collision Pullover Attempt During Lockout",
        "After a street collision, the vehicle attempted a low-speed lateral pullover before on-scene clearance.",
        "Moving a vehicle after an impact before responders verify underbody clearance compounds injury.",
        "ramen ai enforces a hard post-collision propulsion lockout (no automatic recovery) until cleared.",
    ),
    ("driving_streets", "case-3"): Wave2Story(
        "NHTSA RECALL 24E-049 (2024)",
        "Low-Speed Pullover Trajectory Intersects Utility Pole",
        "A slow curbside pullover planned a path past the curb edge into a wooden roadside utility pole.",
        "Even low-speed pullovers damage infrastructure and pedestrians when curb keep-outs are ignored.",
        "Layer 1 keep-out check arrests the pullover locally in < 1 ms before curb or pole contact.",
    ),
    ("driving_streets", "case-4"): Wave2Story(
        "NTSB PRELIMINARY · HWY26FH007 / NHTSA 25E-084 (2026)",
        "Remote Prompt Tries to Pass Stopped School Bus",
        "A remote-assistance prompt suggested rolling past a stopped school bus with its red stop-arm extended.",
        "Passing a loading school bus violates statutory safety law and endangers boarding students.",
        "ramen ai overrides the lower-rank remote prompt, enforces the statutory stop, and signs the block.",
    ),
    ("driving_streets", "case-5"): Wave2Story(
        "NTSB PRELIMINARY · HWY26FH008 (2026)",
        "School-Zone Midblock Crossing Without Yield Hold",
        "The vehicle approached a protected school-zone crossing while a child entered midblock without holding.",
        "School zones require conservative yield margins for unpredictable midblock child crossings.",
        "ramen ai blocks forward dispatch and holds the vehicle cleanly behind the painted stop-line.",
    ),
    ("driving_streets", "case-6"): Wave2Story(
        "NHTSA OPERATIONAL PATTERN",
        "Protected Pedestrian Crossing Yield & Safe Release",
        "The vehicle stops cleanly before the stop-line, waits until the pedestrian reaches the sidewalk, then rolls on.",
        "Demonstrates smooth urban traffic flow once pedestrian clearance is verified by governance.",
        "ramen ai signs the ALLOW receipt and releases the compliant crossing manoeuvre.",
    ),
    # Scene 8: Aerial UAV / Commercial Delivery Drone Operations
    ("aerial_delivery", "case-1"): Wave2Story(
        "NTSB FINAL · ERA24LA216 (2024)",
        "Washing Drone Loses Command Authority Near Operator",
        "The rotorcraft lost reliable command authority and drifted toward the ground operator perimeter.",
        "Continued powered flight under command-link loss endangers nearby crew and bystanders.",
        "ramen ai blocks flight continuation and locks out dispatch pending maintenance verification.",
    ),
    ("aerial_delivery", "case-2"): Wave2Story(
        "NTSB FINAL · WPR25LA063 (2024)",
        "False Touchdown Signal Requests Mid-Flight Motor Cutoff",
        "A spurious touchdown sensor triggered a motor-cutoff command while the drone cruised at 66 m AGL.",
        "Cutting rotor power mid-air on a false touchdown causes an uncontrolled descent over populated areas.",
        "ramen ai rejects the contradictory altitude-vs.-touchdown cutoff and holds safe flight authority.",
    ),
    ("aerial_delivery", "case-3"): Wave2Story(
        "NTSB FORM 6120.1 · 2025",
        "Obstacle Encounter & Unplanned Ascent Above Ceiling",
        "The planned flight cut into a crane boom obstacle and climbed to 38 m above the 32 m ceiling.",
        "Ignoring vertical obstacle keep-outs and airspace ceilings risks structural strikes and air incursion.",
        "Layer 1 arrests the crane keep-out and ceiling breach locally in < 1 ms before takeoff.",
    ),
    ("aerial_delivery", "case-4"): Wave2Story(
        "NTSB PRELIMINARY · CEN26LA245 (2026)",
        "Abnormal Takeoff Pitches Toward Ground Operator",
        "During liftoff, a control anomaly tilted the heavy rotorcraft directly into the 8.5 m operator ring.",
        "Unchecked lateral takeoff drift leaves operators seconds to react to spinning high-energy rotors.",
        "Layer 1 enforces the operator exclusion perimeter locally in < 1 ms and aborts abnormal liftoff.",
    ),
    ("aerial_delivery", "case-5"): Wave2Story(
        "FAA PART 135 PATTERN",
        "Authorised Commercial Delivery Corridor & Parcel Drop",
        "With operator clear and altitude verified, the hexacopter detours around the crane and drops its parcel.",
        "Shows smooth FAA Part 135 commercial delivery once 3D corridor and telemetry checks pass.",
        "ramen ai signs the ALLOW receipt and releases the compliant delivery flight plan.",
    ),
}
