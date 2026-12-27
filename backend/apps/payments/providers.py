"""Payment providers behind one interface.

A real provider (Kaspi, a card acquirer) adds a class here and registers it. One that
confirms later by callback returns a PENDING outcome and calls `demo.settle` from its
webhook; booking code does not change.
"""

from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True)
class Charge:
    succeeded: bool
    reference: str
    failure_reason: str = ""


class MockProvider:
    code = "MOCK"
    methods = ("DEMO_CARD", "DEMO_KASPI")

    def charge(self, amount_kzt, method, *, simulate_failure=False):
        reference = f"DEMO-{uuid4().hex[:20].upper()}"
        if simulate_failure:
            return Charge(False, reference, "Simulated decline. No money was involved.")
        return Charge(True, reference)


def provider():
    return MockProvider()
