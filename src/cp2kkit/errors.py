class KitError(Exception):
    """Expected user-facing error with a stable CLI exit code."""
    code = 2


class AmbiguousProject(KitError):
    code = 3

    def __init__(self, message, *, candidates=None):
        super().__init__(message)
        self.candidates = None if candidates is None else tuple(candidates)


class ParseError(KitError):
    code = 4

    def __init__(self, message, *, line=None):
        super().__init__(message)
        self.line = line


class OutputExists(KitError):
    code = 5


class MissingDependency(KitError):
    code = 6
