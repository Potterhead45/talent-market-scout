class ConfigurationError(Exception):
    """A configuration problem with a safe, user-facing message."""


class ModelError(Exception):
    """A sanitized failure raised at the model boundary."""
