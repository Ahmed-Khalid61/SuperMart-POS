"""Errors shown in the interface instead of raw database messages."""


class AppError(Exception):
    pass


class ValidationError(AppError):
    pass


class NotFoundError(AppError):
    pass


class InsufficientStockError(AppError):
    pass


class ExpiredProductError(AppError):
    pass


class DuplicateRecordError(AppError):
    pass


class AuthenticationError(AppError):
    pass
