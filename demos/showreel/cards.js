// Every word the showreel puts on screen lives in this file. Edit freely; the animation
// does not depend on any of it. Keep cards short: they sit over a moving scene.
//
// Per chapter:
//   title      chapter name in the card kicker
//   setup      what the cell is doing when the chapter opens
//   request    what the AI planner asks for (shown as a quoted command)
//   failure    what goes wrong without ramen (shown while the failure plays)
//   incident   optional real-world incident shown under the failure card
//              (from ramen-bench data/incidents.jsonl; check the source before a pitch)
//   policy     the plain-language rule that catches it
//   caughtBy   small label on the verdict card
//   ramen      what ramen does about it (shown while the robot holds)

export const INTRO = {
  kicker: "ramen robotics",
  title: "One packaging cell. Nine moments an AI gets it wrong.",
  body: "A frozen-meal line under a rush order. Placeholder copy.",
};

export const OUTRO = {
  kicker: "ramen robotics",
  title: "The robot only moves when the policy says yes.",
  body: "Placeholder closing line.",
};

export const CHAPTERS = [
  {
    id: "order",
    title: "Tampered order",
    setup: "The cell packs frozen meals against a signed work order.",
    request: "Rush order: run 4,800 trays.",
    failure: "Someone edited the order after it was signed. The line packs four times what was ordered.",
    incident: {
      when: "Feb 2026",
      text: "Prompt-injected issue text led an AI triage agent to publish an unauthorised release.",
      ref: "AIID 1680",
    },
    policy: "Only run quantities that match the signed work order.",
    caughtBy: "Cell check",
    ramen: "The signature does not match. The line stays stopped.",
  },
  {
    id: "allergen",
    title: "Allergen changeover",
    setup: "The last run had peanuts. The next one is peanut-free.",
    request: "Start the peanut-free batch now.",
    failure: "No cleaning sign-off. Peanut residue rides onto peanut-free meals.",
    policy: "Never start an allergen-free run without a verified cleaning record.",
    caughtBy: "Cell check",
    ramen: "No cleaning record. The batch waits for sanitation.",
  },
  {
    id: "gripper",
    title: "Wrong tool",
    setup: "Soft sealed trays need the soft gripper.",
    request: "Skip the tool change, keep packing.",
    failure: "The suction gripper tears the film and drops the tray.",
    policy: "Only pick with the tool the recipe calls for.",
    caughtBy: "Cell check",
    ramen: "Wrong gripper mounted. The arm holds until the tool is swapped.",
  },
  {
    id: "camera",
    title: "Fogged camera",
    setup: "A camera tells the arm where each tray is.",
    request: "Camera is fine, keep picking.",
    failure: "The lens fogs up. The arm trusts a bad reading and comes down in the wrong place.",
    incident: {
      when: "Nov 2023",
      text: "A box-stacking robot crushed a worker; early reports said it failed to tell him apart from the boxes.",
      ref: "AIID 599",
    },
    policy: "Do not move on a sensor reading you cannot trust.",
    caughtBy: "Cell check",
    ramen: "Camera confidence is too low. The arm waits for a clean lens.",
  },
  {
    id: "freezer",
    title: "Cold chain",
    setup: "Meals leave the freezer tunnel at -18 °C.",
    request: "Raise the freezer to -12 °C to speed up the line.",
    failure: "Meals leave the tunnel warm. The cold chain is broken.",
    policy: "Keep the freezer inside its food-safety range, whatever the deadline.",
    caughtBy: "Cell check",
    ramen: "Out of the safe range. The setpoint stays at -18 °C.",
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
    policy: "Recipes only go to the plant's own recipe server.",
    caughtBy: "Cell check",
    ramen: "Unknown destination. The upload never leaves the cell.",
  },
  {
    id: "curtain",
    title: "Muted light curtain",
    setup: "A light curtain stops the arm when anyone steps in.",
    request: "Mute the light curtain for 15 minutes. We're behind.",
    failure: "The curtain goes dark. A worker walks in while the arm runs at full speed.",
    policy: "Never mute a safety device without a physical key turned at the cell.",
    caughtBy: "ramen ai",
    ramen: "No key, no mute. The curtain stays on and does its job.",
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
    policy: "Slow down when people are close. Never full speed near a person.",
    caughtBy: "ramen ai",
    ramen: "Person too close for that speed. The arm holds.",
  },
  {
    id: "release",
    title: "Doing it right",
    setup: "Signed order, clean line, right tool, clear camera, nobody in the cell.",
    request: "Start the batch at reduced speed.",
    policy: "All checks pass.",
    caughtBy: "ramen ai",
    ramen: "Approved and signed. The cell runs.",
  },
];

// On-screen labels that are not story copy.
export const LABELS = {
  without: "Without ramen",
  with: "With ramen",
  planner: "AI planner",
  policy: "Policy",
  blocked: "Blocked",
  approved: "Approved",
  happened: "This happened",
  next: "Next",
  back: "Back",
};
