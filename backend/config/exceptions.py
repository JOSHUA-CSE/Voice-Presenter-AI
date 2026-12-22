import logging
from rest_framework import status
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """Return a consistent user-safe error envelope matching API_DESIGN.md."""
    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled exception in API view", exc_info=exc)
        return Response(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "An unexpected server error occurred. Please try again.",
                    "details": {},
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = "API_ERROR"
    message = "Request could not be processed."
    details = {}

    if isinstance(exc, ValidationError):
        code = "VALIDATION_ERROR"
        message = "Please check the submitted fields and try again."
        details = response.data if isinstance(response.data, dict) else {"non_field_errors": response.data}
        # Surface first readable validation message
        if isinstance(details, dict):
            for val in details.values():
                if isinstance(val, list) and val:
                    message = str(val[0])
                    break
                if isinstance(val, str):
                    message = val
                    break
    elif isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
        code = "AUTHENTICATION_ERROR"
        message = str(exc.detail) if hasattr(exc, "detail") else "Authentication credentials were not valid."
    elif isinstance(exc, PermissionDenied):
        code = "PERMISSION_DENIED"
        message = "You do not have permission to perform this action."
    elif isinstance(exc, NotFound):
        code = "NOT_FOUND"
        message = "The requested resource was not found."
    elif isinstance(exc, Throttled):
        code = "RATE_LIMITED"
        message = "Too many requests. Please wait a moment before trying again."
    elif isinstance(response.data, dict) and "detail" in response.data:
        message = str(response.data["detail"])

    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }
    return response
