"""Domain-specific exceptions mapped to HTTP status codes at the API boundary."""


class DomainError(Exception):
    """Base class for all EnterpriseOS domain and security errors."""

    status_code: int = 400
    error_code: str = "domain_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AuthenticationError(DomainError):
    """Raised when no verified caller identity is present (fail-closed 401)."""

    status_code = 401
    error_code = "authentication_required"


class AuthorizationError(DomainError):
    """Raised when an authenticated actor lacks authority for an operation (403)."""

    status_code = 403
    error_code = "forbidden"


class NotFoundError(DomainError):
    """Raised when a requested entity does not exist (404)."""

    status_code = 404
    error_code = "not_found"


class ConflictError(DomainError):
    """Raised when an operation violates a uniqueness or state constraint (409)."""

    status_code = 409
    error_code = "conflict"


class ValidationError(DomainError):
    """Raised when business-rule validation fails (422)."""

    status_code = 422
    error_code = "validation_error"


class RateLimitError(DomainError):
    """Raised when a rate-limit policy is exceeded (429)."""

    status_code = 429
    error_code = "rate_limited"

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        *,
        retry_after_seconds: int = 60,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = max(1, retry_after_seconds)


class ServiceUnavailableError(DomainError):
    """Raised when a required security dependency is unavailable (fail-closed 503)."""

    status_code = 503
    error_code = "service_unavailable"
