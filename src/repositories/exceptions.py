"""Domain exceptions raised by the repository layer."""


class RepositoryError(Exception):
    """Base error for data-access failures."""


class NotFoundError(RepositoryError):
    """Raised when a requested record does not exist."""


class ConflictError(RepositoryError):
    """Raised when a uniqueness or foreign-key constraint is violated."""
