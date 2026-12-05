"""Errors the API turns into HTTP responses, plus job failures.

PermanentJobError is not an HTTP error. It tells the worker the same bytes
will fail again, so retrying on a timer would only waste attempts.
"""


class IssueGuardError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadRequest(IssueGuardError):
    status_code = 400
    code = "bad_request"


class Unauthorized(IssueGuardError):
    status_code = 401
    code = "unauthorized"


class Forbidden(IssueGuardError):
    status_code = 403
    code = "forbidden"


class NotFound(IssueGuardError):
    status_code = 404
    code = "not_found"


class Conflict(IssueGuardError):
    status_code = 409
    code = "conflict"


class PayloadTooLarge(IssueGuardError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedMedia(IssueGuardError):
    status_code = 415
    code = "unsupported_media"


class PermanentJobError(Exception):
    """The payload itself is wrong. A backoff will not fix it."""
