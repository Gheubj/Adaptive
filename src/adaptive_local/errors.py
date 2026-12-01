class AdaptiveError(RuntimeError):
    """Base class for actionable Adaptive failures."""


class ConfigurationError(AdaptiveError):
    pass


class ModelNotFoundError(AdaptiveError):
    pass


class RuntimeUnavailableError(AdaptiveError):
    pass


class RuntimeCrashedError(AdaptiveError):
    pass


class InferenceTimeoutError(AdaptiveError):
    pass


class UnsupportedCapabilityError(AdaptiveError):
    pass


class InsufficientResourcesError(AdaptiveError):
    pass
