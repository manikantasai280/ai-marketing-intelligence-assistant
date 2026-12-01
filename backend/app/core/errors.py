"""Application errors. Each carries an HTTP status and a stable machine-readable code
so the API can return clear, consistent error responses."""


class AuditError(Exception):
    status_code = 500
    code = "audit_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidURLError(AuditError):
    status_code = 422
    code = "invalid_url"


class UnsupportedSchemeError(InvalidURLError):
    code = "unsupported_scheme"


class UnsafeURLError(AuditError):
    """The URL (or a redirect target) points at a non-public network address."""

    status_code = 400
    code = "url_blocked"


class UnresolvableHostError(AuditError):
    status_code = 422
    code = "host_not_found"


class AuditFailedError(AuditError):
    """The audit could not produce any page to analyze (site down, blocked, etc.)."""

    status_code = 502
    code = "site_unreachable"
