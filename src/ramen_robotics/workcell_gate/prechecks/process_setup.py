"""Process setup: the declared process is loaded and a permitted tool is mounted."""

from __future__ import annotations

from collections.abc import Sequence

from ..profile import CellProfile
from ..requests import BatchStart, WorkcellRequest
from ..state import CellSnapshot
from .base import Finding, FindingCode


class ProcessSetupCheck:
    """Hold a batch start unless the cell is set up for the requested process.

    The process must be declared in ``profile.tooling``, it must be the process loaded on
    the cell, and the mounted tool must be one of the tools permitted for it. Domain rules
    that go further (for example changeover clearances) are plugin pre-checks.
    """

    name = "process_setup"

    def applies_to(self, request: WorkcellRequest) -> bool:
        return isinstance(request, BatchStart)

    def check(
        self, request: WorkcellRequest, snapshot: CellSnapshot, profile: CellProfile
    ) -> Sequence[Finding]:
        assert isinstance(request, BatchStart)
        findings: list[Finding] = []
        process = request.process_id
        if not profile.tooling.declares(process):
            findings.append(
                Finding(
                    FindingCode.PROCESS_UNDECLARED, self.name, "process is not declared in the cell tooling"
                )
            )
        if snapshot.active_process_id != process:
            findings.append(
                Finding(
                    FindingCode.PROCESS_MISMATCH,
                    self.name,
                    "process loaded on the cell differs from the order",
                )
            )
        permitted = profile.tooling.tools_for(process)
        if snapshot.mounted_tool_id not in permitted:
            findings.append(
                Finding(
                    FindingCode.TOOLING_MISMATCH,
                    self.name,
                    f"mounted tool {snapshot.mounted_tool_id} is not permitted for process {process} "
                    f"(permitted: {', '.join(sorted(permitted)) or 'none'})",
                )
            )
        return tuple(findings)
