"""Check downstream disconnect handling and result authorization boundaries."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import anyio
from starlette.requests import ClientDisconnect

from kavach_prerouter import verified_stream
from kavach_prerouter.errors import GatewayError
from kavach_prerouter.revocations import Revocations
from kavach_prerouter.security import Scope, assert_active, authenticate, issue_token
from kavach_prerouter.stream_resources import ProviderStreamingResponse


ASGI_SCOPE = {"type": "http", "asgi": {"spec_version": "2.4"}}


class Upstream:
    def __init__(self):
        self.closed = 0

    async def aclose(self):
        await anyio.sleep(0)
        self.closed += 1


async def no_receive():
    raise AssertionError("ASGI 2.4 detects disconnects on send.")


class DisconnectTests(unittest.IsolatedAsyncioTestCase):
    async def test_rejected_start_still_closes_provider_without_iterating(self):
        upstream = Upstream()
        started = False

        async def events():
            nonlocal started
            started = True
            yield b"data: test\n\n"

        async def disconnected(_):
            raise OSError("Disconnected on headers.")

        response = ProviderStreamingResponse(events(), upstream)
        with self.assertRaises(ClientDisconnect):
            await response(ASGI_SCOPE, no_receive, disconnected)
        self.assertFalse(started)
        self.assertEqual(upstream.closed, 1)

    async def test_task_group_teardown_shields_provider_close_after_body_started(self):
        upstream = Upstream()
        streaming = anyio.Event()

        async def events():
            yield b"data: first\n\n"
            streaming.set()
            await anyio.sleep_forever()

        async def downstream(_):
            pass

        response = ProviderStreamingResponse(events(), upstream)
        with anyio.fail_after(2):
            async with anyio.create_task_group() as request:
                request.start_soon(response, ASGI_SCOPE, no_receive, downstream)
                await streaming.wait()
                request.cancel_scope.cancel()
        self.assertEqual(upstream.closed, 1)

    async def test_revocation_between_checked_frames_blocks_remaining_bytes(self):
        with TemporaryDirectory() as directory:
            ledger = Revocations.initialize(Path(directory) / "live-revocations.db")
            key = b"k" * 32
            token = issue_token(key, Scope(
                "tenant-a", "matter-a", "session-a", domain="personal", task="reminder",
                actor="submitter", capabilities=frozenset({"submit"}),
            ), revocations=ledger)
            scope = authenticate(key, f"Bearer {token}", ledger)

            async def verify_active():
                assert_active(scope)

            frames = verified_stream.active_frames((b"safe initial envelope", b"checked answer"), verify_active)
            try:
                self.assertEqual(await anext(frames), b"safe initial envelope")
                ledger.revoke(scope.jti)
                with self.assertRaises(GatewayError) as denied:
                    await anext(frames)
                self.assertEqual(denied.exception.code, "credential_revoked")
            finally:
                await frames.aclose()
