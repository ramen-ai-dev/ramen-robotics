# Security Policy

## Reporting a Security Issue

Please report suspected security issues in ramen robotics privately rather than opening a public GitHub issue or pull request.

You can report privately through either channel:

1. **GitHub Private Vulnerability Reporting:** Use the Security tab on [ramen-ai-dev/ramen-robotics](https://github.com/ramen-ai-dev/ramen-robotics/security/advisories/new).
2. **Email:** Send details to `contact@ramenai.dev`.

Include a clear description of the affected module or entrypoint, minimal reproduction steps, and the version or commit SHA tested. Please avoid including live API keys or private credentials in reports.

## Scope

This policy covers the `ramen-robotics` Python package, its task-dispatch gate, contributor modules (`vla_guard`, `workcell_gate`, `ros2_bridge`, `lab_automation`, `system2_harness`, `mission_and_data`, `accelerator_kit`), local simulator demos, and benchmark adapters in this repository.

Issues in upstream dependencies such as ramen foundry (`ramen-foundry`) or `ramen-ai-core` can also be reported to `contact@ramenai.dev` and will be routed to the appropriate maintainers.

## Response Expectations

- We acknowledge private reports within 3 business days.
- We coordinate fixes, regression tests, and release timing before public disclosure.
- Public commits describe tightened invariants neutrally while private advisories credit reporters as requested.
