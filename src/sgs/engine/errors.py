class EngineError(Exception):
    """Base class for rule-engine failures."""


class DecisionRejectedError(EngineError):
    """A policy's answer was malformed or not in the offered legal choice."""

    def __init__(self, decision_id: int, reason: str) -> None:
        self.decision_id = decision_id
        self.reason = reason
        super().__init__(f"decision {decision_id} rejected: {reason}")


class ObservationUnavailableError(EngineError):
    """No rule-side observer was installed before a decision was requested."""


class DeckExhaustedError(EngineError):
    """A rule asked for more cards than the deck currently contains."""


class InvalidEffectOrigin(EngineError):
    """An Effect request was forged or belongs to a different game runtime."""


class TriggerIdentityError(EngineError):
    """A trigger source returned a missing, invalid or duplicate declaration identity."""
