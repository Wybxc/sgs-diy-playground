class EffectRuntimeError(Exception):
    """Base class for failures in the effect runtime itself."""


class InvalidYieldError(EffectRuntimeError):
    """A driven program yielded something that is not an Effect."""


class DriverStateError(EffectRuntimeError):
    """A driver was resumed or closed in a state that does not allow it."""


class StepBudgetExceeded(EffectRuntimeError):
    """Diagnostic step budget was exhausted.

    This is not a timeout mechanism. An unbounded synchronous loop never yields
    to the driver and must be stopped outside this process.
    """


class UnhandledEffectError(EffectRuntimeError):
    """A handler received an effect it does not understand."""


class UnexpectedTerminationError(EffectRuntimeError):
    """``run`` received a terminal outcome; use ``run_outcome`` to consume it."""

    def __init__(self, outcome: object) -> None:
        self.outcome = outcome
        super().__init__("program terminated with a normal control outcome")


class FrameFinalizationError(EffectRuntimeError):
    """A suspended frame failed while the driver was closing it."""


class ExecutionClosedError(EffectRuntimeError):
    """A closed game/authority rejected an attempted operation."""


class CleanupViolationError(EffectRuntimeError):
    """A frame finalizer attempted to start new game semantics while closing."""


class InvalidSelectionError(EffectRuntimeError):
    """A decision response is not valid for the offered choice."""


class ChoiceUnavailableError(EffectRuntimeError):
    """A rule-side choice has no provable/available legal completion.

    This is not a policy's invalid answer: the rule either failed to find any
    satisfying combination or exceeded its bounded constraint-search budget.
    """
