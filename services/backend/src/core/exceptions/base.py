class AppError(Exception):
    pass


class ClientError(AppError):
    pass


class AlreadyExistsError(ClientError):
    pass


class ServiceUnavailableError(ClientError):
    pass


class ScriptRunFailedError(ClientError):
    pass


class NotFoundError(AppError):
    pass


class ScriptUnavailableError(ClientError):
    pass


class ScriptMismatchError(ClientError):
    pass
