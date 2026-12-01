"""Tie a provider's streaming connection to the downstream ASGI response."""

from anyio import CancelScope
from starlette.responses import StreamingResponse


async def close_provider(response):
    # Starlette cancels the streaming task when the subscriber disconnects.
    # HTTPX needs an await to return the connection to its pool.
    with CancelScope(shield=True):
        await response.aclose()


class ProviderStreamingResponse(StreamingResponse):
    def __init__(self, content, upstream):
        super().__init__(content, media_type="text/event-stream",
                         headers={"Cache-Control": "no-store"})
        self.upstream = upstream

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # The client may disconnect before the event iterator starts.
            await close_provider(self.upstream)
