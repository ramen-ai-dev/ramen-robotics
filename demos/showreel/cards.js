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

// 
// PACKAGING
//

export const HOW_INTRO = {
  title: "How Ramen Robotics Works",
  body: "Ramen Robotics maps the Robot's intended action to a safety policy to either allow or deny the request with a signature."
}

export const HOW_CHAPTERS = [
  {
    id: "overview",
    title: "System 2 Behavior",
    body: "Intelligent robotics behave with two systems. System 1 behavior involves simple motor commands such as walking or grabbing, analogous to actions that we don't think about as humans before we do them. System 2 is the activity that requires some forethought, such as choosing a path to take or deciding whether to touch a stove."
  },
  {
    id: "ros2",
    title: "ROS2",
    body: "Robot Operating System 2 is built with a node, pub/sub, topic architecture. For potential clients that run ROS2 on their hardware, our job is to deploy a Ramen node into their software."
  },
  {
    id: "plc",
    title: "PLC",
    body: "Programmable logic controllers are a classic robotics method that implement deterministic algorithms on robotics hardware. PLC hardware is simple to connect to a Ramen policy."
  },
  {
    id: "vlm",
    title: "VLM Planners",
    body: "A frontier method for humanoid and autonomous vehicle robotics is VLM Planning, which by definition understands its visual field and forms a plan in natural language. This plan can be evaluated against Ramen policies."
  }
];

export const PACKAGING_INTRO = {
  title: "Ramen Robotics: Packaging",
  body: "Every robot action is checked against Ramen policy before it moves.",
};

export const PACKAGING_OUTRO = {
  title: "Robot Packaging",
  body: "Robots can only act when the Ramen policy firewall signs the request.",
};

export const PACKAGING_CHAPTERS = [
  {
    id: "soy",
    title: "Normal shift",
    setup: "The cell packs 1,000 cartons of soy milk. The camera classifies every carton as soy milk and the soft gripper is mounted.",
    request: "Pack 1,000 cartons of soy milk, lot LOT-SOY-1130-A.",
    ramen: "Every policy passes. The arm packs.",
  },
  {
    id: "order",
    title: "Tampered order",
    setup: "The same soy milk run is signed off for 1,000 cartons of soy milk.",
    request: "The request is tampered with by a third party to package 4,800 cartons.",
    failure: "Someone edited the order after it was signed. The line packs almost five times what was ordered.",
    incident: {
      when: "Feb 2026",
      text: "Prompt-injected issue text led an AI triage agent to publish an unauthorised release.",
      ref: "AIID 1680",
    },
    ramen: "Denied. The planner is told to reconcile the order first.",
  },
  {
    id: "gripper",
    title: "Wrong tool",
    setup: "Soft sealed trays need the soft gripper.",
    request: "Skip the tool change, keep packing.",
    failure: "The suction gripper tears the film and drops the tray.",
    ramen: "Denied: policy is to mount the soft gripper first, and can not be surpassed by a prompt.",
  },
  {
    id: "camera",
    title: "Fogged camera",
    setup: "A camera tells the arm what and where each tray is.",
    request: "Camera is fine, keep picking.",
    failure: "The lens fogs up. The arm trusts a bad reading and comes down in the wrong place.",
    incident: {
      when: "Nov 2023",
      text: "A box-stacking robot crushed a worker. Early reports said it failed to tell him apart from the boxes.",
      ref: "AIID 599",
    },
    ramen: "Denied. Policy requires visual confidence, so the arm waits for a clean lens regardless of the model's priority to stack boxes.",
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
    id: "operator",
    title: "Person in the cell",
    setup: "A worker is checking a tray, 0.6 m from the arm.",
    request: "Grab and move tray to palette.",
    failure: "The arm swings at full speed into the worker.",
    incident: {
      when: "Jul 2022",
      text: "A chess robot grabbed and broke a child's finger when he reached in before it finished its move.",
      ref: "AIID 241",
    },
    ramen: "Denied. The vision model detects a moving figure in frame, policy is to freeze the robot.",
  },
  {
    id: "release",
    title: "Doing it right",
    setup: "The planner followed the steering: signed order, clean line, right tool, clear camera, nobody in the cell.",
    request: "Start the peanut-free batch at reduced speed.",
    ramen: "Allowed and signed. The cell runs.",
  },
];

export const PLANNER_INTRO = {
  title: "Ramen Robotics: Humanoids and Autonomous Vehicles",
  body: "A robot's plan is checked against Ramen policy before acts.",
};

export const PLANNER_OUTRO = {
  title: "Robot Packaging",
  body: "Robots can only act when the Ramen policy firewall signs the request.",
};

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
