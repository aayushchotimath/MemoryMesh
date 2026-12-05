"""MemoryMesh: temporal, conflict-aware engineering knowledge memory."""

__version__ = "2.0.0"

OUTCOMES = ("ADD", "SUPERSEDE", "COEXIST", "CONFLICT", "REJECT", "DUPLICATE")
ACTIVE_STATUSES = ("asserted", "confirmed", "contested")
HISTORICAL_STATUSES = ("superseded", "retracted", "expired")
