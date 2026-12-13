class AppError(Exception):
    """Erro de negócio convertido em resposta HTTP pelo handler em main.py."""

    status_code = 400

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class NaoEncontradoError(AppError):
    status_code = 404


class ConflitoError(AppError):
    status_code = 409


class RegraNegocioError(AppError):
    status_code = 422
