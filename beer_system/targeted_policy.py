"""Preflight policy for narrowly scoped, auditable collection runs.

This module deliberately contains guardrails rather than anti-detection tricks.
It rejects configurations that would turn a UI observation into an unbounded
or unauthorized crawler.  Authorized exports and offline response fixtures can
be processed without a device; consumer UI work remains one-device/one-worker.
"""
from dataclasses import dataclass, asdict
from typing import Any, Mapping


class TargetedPolicyError(ValueError):
    """The requested run is outside the approved collection envelope."""


@dataclass(frozen=True)
class TargetedRunPolicy:
    source_kind: str = "consumer_ui"
    authorization_scope: str = "normal_public_page"
    worker_count: int = 1
    max_pages_per_target: int = 12
    max_retries_per_target: int = 2
    stop_on_access_block: bool = True
    preserve_raw_evidence: bool = True
    proxy_rotation: bool = False
    identity_spoofing: bool = False
    private_signature_replay: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_targeted_policy(values: Mapping[str, Any] | None = None) -> TargetedRunPolicy:
    """Validate a run policy before any device mutation or network request."""
    raw = TargetedRunPolicy().as_dict()
    if values:
        raw.update(values)
    policy = TargetedRunPolicy(**raw)
    if policy.source_kind not in {"consumer_ui", "authorized_export", "authorized_api", "offline_fixture"}:
        raise TargetedPolicyError("unsupported_source_kind")
    if not policy.authorization_scope.strip():
        raise TargetedPolicyError("authorization_scope_required")
    if policy.worker_count != 1 and policy.source_kind == "consumer_ui":
        raise TargetedPolicyError("consumer_ui_requires_one_worker")
    if not 1 <= policy.max_pages_per_target <= 60:
        raise TargetedPolicyError("page_budget_must_be_1_to_60")
    if not 0 <= policy.max_retries_per_target <= 2:
        raise TargetedPolicyError("retry_budget_must_be_0_to_2")
    if not policy.stop_on_access_block:
        raise TargetedPolicyError("access_block_must_stop_run")
    if not policy.preserve_raw_evidence:
        raise TargetedPolicyError("raw_evidence_required_for_audit")
    if policy.proxy_rotation:
        raise TargetedPolicyError("proxy_rotation_is_not_a_compliance_control")
    if policy.identity_spoofing:
        raise TargetedPolicyError("identity_spoofing_forbidden")
    if policy.private_signature_replay:
        raise TargetedPolicyError("private_signature_replay_forbidden")
    if policy.source_kind in {"authorized_api", "authorized_export"} and policy.authorization_scope == "normal_public_page":
        raise TargetedPolicyError("authorized_scope_must_be_declared")
    return policy

