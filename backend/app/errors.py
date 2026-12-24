"""Errors the API sends back as {"error": msg} with an HTTP status, the shape every page expects."""


class ApiError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def not_found() -> ApiError:
    return ApiError(404, "Not found.")


def bad_request() -> ApiError:
    return ApiError(400, "Bad request.")
