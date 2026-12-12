"""Independent checks on the serialized wire after local masking."""
import json

import pytest

from kavach_prerouter.egress_guard import check_egress
from kavach_prerouter.errors import GatewayError

MASK = "[PRIVATE_2_ab123456]"


@pytest.mark.parametrize("text", [
    "Sign in with qXkJpmVzDcr.",
    "Access with ABCDxYexample.",
    "Use this to unlock your account: fGa1QmSdx82.",
    "For payment, enter 071 when prompted.",
    "Confirm 842 to complete authentication.",
    "Security check: please provide ４３２.",
    "| HTTP Cookie | theme=blue |",
    f"| Cookie | {MASK}=tail |",
    f"Cookie: {MASK}|profile=fictional",
])
def test_hold_residual_credentials(text):
    with pytest.raises(GatewayError, match="egress_privacy_hold"):
        check_egress(json.dumps({"content": text}).encode())


@pytest.mark.parametrize("text", [
    "Payment report: confirm 341 units.",
    "Security: verify 341.50 dollars.",
    "Login returned status 403.",
    "Verify 534 when prompted by inventory control.",
    "Access QuickBooksOnline2026 for details.",
    "Login with SingleSignOn.",
    f"| Cookie | {MASK} |",
    f"| Cookie | session={MASK} |",
    "| Cookie | Status |",
])
def test_safe_public_values_and_masked_credentials(text):
    check_egress(json.dumps({"content": text}).encode())
