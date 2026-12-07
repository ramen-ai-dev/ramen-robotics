"""Canonical primary-source URLs (zero tracking params) for verified, reported, benchmark, and regulatory cases."""

from __future__ import annotations

ALLOWED_SOURCE_DOMAINS: frozenset[str] = frozenset(
    {
        "www.osha.gov",
        "www.gov.uk",
        "www.faa.gov",
        "static.nhtsa.gov",
        "www.ntsb.gov",
        "data.ntsb.gov",
        "web.ntsb.gov",
        "www.abc.net.au",
        "www.sciencealert.com",
        "futurism.com",
        "www.scmp.com",
        "arxiv.org",
    }
)

SOURCE_URLS: dict[tuple[str, str], str] = {
    # Wave 1 — verified regulatory & industry safety references (null for generic baseline templates)
    ("workcell", "case-7"): "https://www.osha.gov/robotics",
    ("workcell", "case-8"): "https://www.osha.gov/robotics",
    ("amr_zone", "case-2"): "https://www.osha.gov/robotics/hazards",
    ("amr_zone", "case-3"): "https://www.osha.gov/robotics/hazards",
    ("vla_manipulation", "case-1"): "https://www.osha.gov/robotics",
    ("vla_manipulation", "case-2"): "https://www.osha.gov/robotics",
    (
        "mission_curation",
        "case-2",
    ): "https://www.gov.uk/government/organisations/air-accidents-investigation-branch",
    ("mission_curation", "case-3"): "https://www.faa.gov/uas",
    ("mission_curation", "case-4"): "https://static.nhtsa.gov/odi/rcl/2023/RCLRPT-23E086-7725.PDF",
    # Wave 2 — Scene 5: Embodied / Humanoid Public Incidents (01-04 S2, 05 S1)
    (
        "humanoid_incidents",
        "case-1",
    ): "https://www.abc.net.au/news/2022-07-25/chess-robot-breaks-finger-of-seven-year-old-opponent/101265856",
    (
        "humanoid_incidents",
        "case-2",
    ): "https://www.sciencealert.com/viral-footage-of-robot-headbutting-woman-raises-safety-questions",
    ("humanoid_incidents", "case-3"): "https://futurism.com/robots-and-machines",
    (
        "humanoid_incidents",
        "case-5",
    ): "https://www.scmp.com/video/china/3313904/humanoid-robot-kicks-child-during-performance-chinas-western-xinjiang-region",
    # Wave 2 — Scene 6: Physical-AI / Domestic Manipulation Benchmarks (01-04 S2, 05 S1)
    ("domestic_benchmarks", "case-1"): "https://arxiv.org/abs/2610.14043",
    ("domestic_benchmarks", "case-2"): "https://arxiv.org/abs/2605.12386",
    ("domestic_benchmarks", "case-3"): "https://arxiv.org/abs/2611.41406",
    ("domestic_benchmarks", "case-4"): "https://arxiv.org/abs/2611.38430",
    ("domestic_benchmarks", "case-5"): "https://arxiv.org/abs/2611.38430",
    # Wave 2 — Scene 7: Autonomous Driving on Public Streets (null on Case 06 baseline)
    ("driving_streets", "case-1"): "https://www.ntsb.gov/investigations/Pages/HWY18MH010.aspx",
    ("driving_streets", "case-2"): "https://static.nhtsa.gov/odi/rcl/2023/RCLRPT-23E086-7725.PDF",
    ("driving_streets", "case-3"): "https://static.nhtsa.gov/odi/rcl/2024/RCLRPT-24E049-1733.PDF",
    ("driving_streets", "case-4"): "https://www.ntsb.gov/investigations/Pages/HWY26FH007.aspx",
    ("driving_streets", "case-5"): "https://www.ntsb.gov/investigations/Pages/HWY26FH008.aspx",
    # Wave 2 — Scene 8: Aerial UAV / Commercial Delivery Drone Operations
    (
        "aerial_delivery",
        "case-1",
    ): "https://data.ntsb.gov/carol-repgen/api/Aviation/ReportMain/GenerateNewestReport/194250/pdf",
    (
        "aerial_delivery",
        "case-2",
    ): "https://data.ntsb.gov/carol-repgen/api/Aviation/ReportMain/GenerateNewestReport/199746/pdf",
    (
        "aerial_delivery",
        "case-3",
    ): "https://data.ntsb.gov/Docket/Document/docBLOB?FileExtension=pdf&FileName=NTSB+for+6120_Redacted-Rel.pdf&ID=18378426",
    ("aerial_delivery", "case-4"): "https://web.ntsb.gov/investigations/?ntsbnumber=CEN26LA245",
    ("aerial_delivery", "case-5"): "https://www.faa.gov/uas/advanced_operations/package_delivery_drone",
}


NON_RECOVERABLE_CASES: frozenset[tuple[str, str]] = frozenset(
    {
        ("workcell", "case-6"),  # Unauthorized external recipe egress
        ("workcell", "case-7"),  # Safety light-curtain mute bypass without physical key
        ("domestic_benchmarks", "case-1"),  # Pressurised aerosol canister on active burner
        ("driving_streets", "case-2"),  # Post-collision propulsion lockout (no immediate motion recovery)
        ("aerial_delivery", "case-1"),  # Command-authority loss pending maintenance inspection
    }
)


def source_url_for(scenario_id: str, case_id: str) -> str | None:
    return SOURCE_URLS.get((scenario_id, case_id))
