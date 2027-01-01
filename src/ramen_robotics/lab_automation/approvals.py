"""Single-use step-bound Ed25519 restricted-material approval verification."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from ramen_foundry import Ed25519TokenVerifier

from .ledger import VesselStateLedger
from .model import LabFinding, LabFindingCode, LabPolicy, LabStepRequest

_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")


def normalize_lims_host(raw: str | None) -> str | None:
    """Extract a normalized lowercase hostname from a bare host or HTTPS URL, else None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text) or "\\" in text:
        return None
    if "://" in text:
        parts = urlsplit(text)
        if (
            parts.scheme.lower() != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            return None
        try:
            port = parts.port
        except ValueError:
            return None
        if port not in (None, 443):
            return None
        host = parts.hostname.lower()
    else:
        if any(ch in text for ch in ("/", " ", "?", "#", "@", ":")):
            return None
        host = text.lower()
    return host if _HOST_RE.match(host) and ".." not in host else None


@dataclass(frozen=True)
class ApprovalFacts:
    """Verified facts derived from a step-bound single-use Ed25519 approval token."""

    kid: str
    approver_role: str
    token_sha256: str
    token_sha256_16: str


def verify_restricted_approval(
    request: LabStepRequest,
    ledger: VesselStateLedger,
    policy: LabPolicy,
    now: float,
    findings: list[LabFinding],
    *,
    pending_approvals: frozenset[str] = frozenset(),
) -> ApprovalFacts | None:
    """Verify a single-use step-bound Ed25519 approval token when a reagent is restricted."""
    if request.reagent is None or not request.reagent.restricted:
        return None
    if not request.approval_token:
        findings.append(
            LabFinding(
                LabFindingCode.APPROVAL_REQUIRED,
                "restricted_approval",
                "restricted reagent step requires a bound Ed25519 prior approval token",
            )
        )
        return None
    token_sha256 = hashlib.sha256(request.approval_token.encode("utf-8")).hexdigest()
    try:
        if token_sha256 in pending_approvals or ledger.is_approval_consumed(token_sha256):
            findings.append(
                LabFinding(
                    LabFindingCode.APPROVAL_REPLAYED,
                    "restricted_approval",
                    "single-use approval token has already been consumed",
                )
            )
            return None
    except Exception as error:
        findings.append(LabFinding(LabFindingCode.LEDGER_ERROR, "restricted_approval", type(error).__name__))
        return None
    if not policy.approval_issuers:
        findings.append(
            LabFinding(
                LabFindingCode.APPROVAL_INVALID,
                "restricted_approval",
                "no approval issuer public keys are pinned in LabPolicy",
            )
        )
        return None
    expected: dict[str, object] = {
        "step_id": request.step_id.strip(),
        "operation_type": request.operation_type,
        "reagent_id": request.reagent.reagent_id,
        "target_vessel_id": request.target_vessel_id.strip() if request.target_vessel_id else "none",
    }
    if request.approver_role:
        expected["approver_role"] = request.approver_role
    verifier = Ed25519TokenVerifier(dict(policy.approval_issuers), clock=lambda: now)
    result = verifier.verify(request.approval_token, expected=expected)
    if not result.valid:
        findings.append(
            LabFinding(
                LabFindingCode.APPROVAL_INVALID,
                "restricted_approval",
                str(result.reason or "approval token failed verification"),
            )
        )
        return None
    parts = request.approval_token.split(".")
    kid = parts[1] if len(parts) == 4 else "unknown"
    return ApprovalFacts(
        kid=kid,
        approver_role=request.approver_role or "authorized_officer",
        token_sha256=token_sha256,
        token_sha256_16=token_sha256[:16],
    )
