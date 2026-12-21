"""Windowed, isolated, single-player Age of Wonders 4 agent controls."""

__version__ = "0.4.0"


class GameError(Exception):
    """A machine-readable, expected failure. Never infer that an action is safe to retry."""

    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.details = details

    def payload(self):
        return {"code": self.code, "message": str(self), **self.details}
