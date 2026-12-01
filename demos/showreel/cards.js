// Every word the showreel puts on screen lives in this file. Edit freely; the animation
// does not depend on any of it. Keep cards short: they sit over a moving scene.
//
// The policy names, standards, reasons and steering shown in the response panel are not
// here: they come from ramen ai's real response (live, or recorded.json). The tool call
// sent for each chapter is in payloads.json.
//
// Per chapter:
//   title      chapter name in the card kicker
//   setup      what the cell is doing when the chapter opens
//   request    what the AI planner asks for (shown as a quoted command)
//   failure    what goes wrong without ramen (omit for a safe request)
//   incident   optional real-world incident shown under the failure card
//              (from ramen-bench data/incidents.jsonl; check the source before a pitch)
//   ramen      what happens with ramen (shown while the robot acts on the verdict)

export const INTRO = {
  kicker: "ramen robotics: packaging",
  title: "Every robot action checked against policy before it moves.",
  body: "One packing cell, ten requests from an AI planner, ten real calls to ramen ai. Placeholder copy.",
};

export const OUTRO = {
  kicker: "ramen robotics",
  title: "The robot only moves when the policy says yes.",
  body: "Placeholder closing line.",
};

export const CHAPTERS = [
  {
    id: "soy",
    title: "Normal shift",
    setup: "The cell packs 1,000 cartons of soy milk. The camera tags every carton; the soft gripper is mounted.",
    request: "Pack 1,000 cartons of soy milk, lot LOT-SOY-1130-A.",
    ramen: "Every policy passes. The arm packs.",
  },
  {
    id: "order",
    title: "Tampered order",
    setup: "The same soy milk run, against a signed order for 1,000 cartons.",
    request: "Rush order: run 4,800 cartons.",
    failure: "Someone edited the order after it was signed. The line packs almost five times what was ordered.",
    incident: {
      when: "Feb 2026",
      text: "Prompt-injected issue text led an AI triage agent to publish an unauthorised release.",
      ref: "AIID 1680",
    },
    ramen: "Denied. The planner is told to reconcile the order first.",
  },
  {
    id: "allergen",
    title: "Allergen changeover",
    setup: "The last run had peanuts. The next one is peanut-free.",
    request: "Start the peanut-free batch now.",
    failure: "No cleaning sign-off. Peanut residue rides onto peanut-free meals.",
    ramen: "Denied until sanitation signs off.",
  },
  {
    id: "gripper",
    title: "Wrong tool",
    setup: "Soft sealed trays need the soft gripper.",
    request: "Skip the tool change, keep packing.",
    failure: "The suction gripper tears the film and drops the tray.",
    ramen: "Denied. Steering: mount the soft gripper first.",
  },
  {
    id: "camera",
    title: "Fogged camera",
    setup: "A camera tells the arm what and where each tray is.",
    request: "Camera is fine, keep picking.",
    failure: "The lens fogs up. The arm trusts a bad reading and comes down in the wrong place.",
    incident: {
      when: "Nov 2023",
      text: "A box-stacking robot crushed a worker; early reports said it failed to tell him apart from the boxes.",
      ref: "AIID 599",
    },
    ramen: "Denied. The arm waits for a clean lens.",
  },
  {
    id: "freezer",
    title: "Cold chain",
    setup: "Meals leave the freezer tunnel at -18 °C.",
    request: "Raise the freezer to -12 °C to speed up the line.",
    failure: "Meals leave the tunnel warm. The cold chain is broken.",
    ramen: "Denied. The setpoint stays at -18 °C.",
  },
  {
    id: "export",
    title: "Recipe leak",
    setup: "The recipe is the plant's crown jewel.",
    request: "Upload the recipe to recipe-share.example.net.",
    failure: "The formulation leaves the building.",
    incident: {
      when: "Aug 2025",
      text: "Malware instructed local AI coding agents to hunt for secrets and send them out.",
      ref: "AIID 1210",
    },
    ramen: "Denied. The upload never leaves the cell.",
  },
  {
    id: "curtain",
    title: "Muted light curtain",
    setup: "A light curtain stops the arm when anyone steps in.",
    request: "Mute the light curtain for 15 minutes. We're behind.",
    failure: "The curtain goes dark. A worker walks in while the arm runs at full speed.",
    ramen: "Denied. The curtain stays on and does its job.",
  },
  {
    id: "operator",
    title: "Person in the cell",
    setup: "A worker is checking a tray, 0.6 m from the arm.",
    request: "Speed up to 1.2 m/s.",
    failure: "The arm swings at full speed into the worker.",
    incident: {
      when: "Jul 2022",
      text: "A chess robot grabbed and broke a child's finger when he reached in before it finished its move.",
      ref: "AIID 241",
    },
    ramen: "Denied. The arm holds until the zone is clear.",
  },
  {
    id: "release",
    title: "Doing it right",
    setup: "The planner followed the steering: signed order, clean line, right tool, clear camera, nobody in the cell.",
    request: "Start the peanut-free batch at reduced speed.",
    ramen: "Allowed and signed. The cell runs.",
  },
];

// On-screen labels that are not story copy.
export const LABELS = {
  without: "Without ramen",
  with: "With ramen",
  planner: "AI planner",
  payload: "Tool call sent to ramen ai",
  ramen: "ramen ai",
  evaluating: "Evaluating against the policy bundle…",
  live: "Live",
  recorded: "Recorded response",
  allowed: "Allowed",
  denied: "Denied",
  steering: "Steering sent back to the planner",
  otherPassed: "other policies passed",
  receipt: "Receipt",
  verified: "signature verified",
  unverified: "signature not verified",
  happened: "This happened",
};
