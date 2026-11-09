import pytest

from beer_system.targeted_policy import TargetedPolicyError, validate_targeted_policy


def test_ui_policy_is_single_worker_and_bounded():
    policy = validate_targeted_policy({"max_pages_per_target": 20, "max_retries_per_target": 1})
    assert policy.worker_count == 1
    assert policy.stop_on_access_block is True


@pytest.mark.parametrize("override", [
    {"worker_count": 2},
    {"max_retries_per_target": 3},
    {"proxy_rotation": True},
    {"identity_spoofing": True},
    {"private_signature_replay": True},
    {"stop_on_access_block": False},
])
def test_unsafe_policy_is_rejected(override):
    with pytest.raises(TargetedPolicyError):
        validate_targeted_policy(override)


def test_authorized_source_requires_explicit_scope():
    with pytest.raises(TargetedPolicyError):
        validate_targeted_policy({"source_kind": "authorized_api"})
    policy = validate_targeted_policy({"source_kind": "authorized_api", "authorization_scope": "merchant_catalog_read"})
    assert policy.source_kind == "authorized_api"

