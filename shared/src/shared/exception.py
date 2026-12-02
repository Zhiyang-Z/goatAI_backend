from fastapi import Request, status
from fastapi.responses import JSONResponse

from shared.utils import SVC

class ServiceException(Exception):
    def __init__(self, source: SVC, status_code: int, detail: str):
        self.source = source
        self.status_code = status_code
        self.detail = detail

def global_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, ServiceException):
        exc_msg = f"[{exc.source.value}]: {exc.detail}"
        return JSONResponse(
            status_code=exc.status_code,
            content=exc_msg,
        )
    else:
        exc_msg = f"[General_Error]: {str(exc)}"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=exc_msg,
        )