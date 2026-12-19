class DomainError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class NotFoundError(DomainError):
    pass


class AccessDeniedError(DomainError):
    pass


class ConflictError(DomainError):
    pass


class InvalidDataError(DomainError):
    pass
