"""Sierra's whole-trial retry policy for model and session failures."""

class InvalidReply(ValueError):
    """The model response cannot be parsed as an assistant action."""


class TauModelFailure(RuntimeError):
    """The solver exhausted its SDK retries for a transient provider failure."""


class TauSessionFailure(RuntimeError):
    """The native session failed before returning a valid state."""


class TauAgentError(RuntimeError):
    """A permanent provider or host failure. Do not grade or repeat the trial."""


def solver_retry_settings() -> dict:
    # Domain tool errors and normal zeros stay in the original conversation.
    names = [cls.__name__ for cls in (InvalidReply, TauModelFailure, TauSessionFailure)]
    return {
        "retry": {"max_retries": 3, "include_exceptions": names},
        "override_error_policy": {
            name: {"should_retry": name in names, "should_grade": False, "has_valid_reward": False}
            for name in [*names, TauAgentError.__name__]
        },
    }
