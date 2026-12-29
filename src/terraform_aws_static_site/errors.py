"""Typed errors. The API layer maps these to status codes; the CLI maps
them to exit codes. Callers never have to string-match exception text."""
from __future__ import annotations

class TfStaticError(Exception):
    """Base error with a stable machine-readable code."""
    code = "error"
    status = 500
    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code

class ValidationError(TfStaticError):
    code = "validation_error"; status = 400

class NotFoundError(TfStaticError):
    code = "not_found"; status = 404

class ConflictError(TfStaticError):
    code = "conflict"; status = 409

class ConfigError(TfStaticError):
    code = "config_error"; status = 500

class StorageError(TfStaticError):
    code = "storage_error"; status = 500
