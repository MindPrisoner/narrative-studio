from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_REQUEST_BYTES = 8 * 1024 * 1024


class RequestSizeLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        length = headers.get(b"content-length")
        if length is not None:
            try:
                size = int(length)
            except ValueError:
                return await JSONResponse({"detail": "请求长度无效"}, 400)(scope, receive, send)
            if size < 0 or size > MAX_REQUEST_BYTES:
                return await JSONResponse({"detail": "请求体过大"}, 413)(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_REQUEST_BYTES:
                    raise HTTPException(413, "请求体过大")
            return message

        await self.app(scope, limited_receive, send)
