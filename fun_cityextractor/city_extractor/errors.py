class ExtractionError(Exception):
    """An explicit failure, never an empty extraction result."""


class ConfigurationError(ExtractionError):
    pass


class RegistryError(ExtractionError):
    pass


class ModelError(ExtractionError):
    pass


class ModelRefusalError(ModelError):
    """The provider explicitly refused the request or response."""


class BoundError(ExtractionError):
    pass
