import asyncio
import threading

import httpx


def test_request_limit_holds_during_streaming_without_blocking_readiness():
    from kavach_prerouter.admission import Admission, AdmissionMiddleware

    async def run():
        running = asyncio.Event()
        finish = asyncio.Event()

        async def streaming(scope, _receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            if scope["path"] == "/stream":
                await send({"type": "http.response.body", "body": b"first", "more_body": True})
                running.set()
                await finish.wait()
            await send({"type": "http.response.body", "body": b"complete"})

        app = AdmissionMiddleware(streaming, Admission(max_in_flight=1, workers=1))
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            first = asyncio.create_task(client.get("/stream"))
            try:
                await asyncio.wait_for(running.wait(), timeout=1)
                busy = await client.get("/v1/chat/completions")
                assert busy.status_code == 429
                assert busy.headers["retry-after"] == "1"
                assert busy.json()["error"]["code"] == "gateway_busy"
                assert (await client.get("/readyz")).status_code == 200
            finally:
                finish.set()
            assert (await first).text == "firstcomplete"
            assert (await client.get("/after")).status_code == 200

    asyncio.run(run())


def test_offload_cancellation_does_not_release_a_running_worker():
    from kavach_prerouter.admission import Admission

    async def run():
        admission = Admission(max_in_flight=2, workers=1)
        loop = asyncio.get_running_loop()
        running = asyncio.Event()
        finished = threading.Event()
        second_started = asyncio.Event()

        def first_job():
            loop.call_soon_threadsafe(running.set)
            if not finished.wait(timeout=3):
                raise AssertionError("test worker timed out")

        def second_job():
            loop.call_soon_threadsafe(second_started.set)
            return "ok"

        first = asyncio.create_task(admission.offload(first_job))
        try:
            await asyncio.wait_for(running.wait(), timeout=1)
            first.cancel()
            try:
                await first
            except asyncio.CancelledError:
                pass
            second = asyncio.create_task(admission.offload(second_job))
            await asyncio.sleep(0.05)
            assert not second_started.is_set()
        finally:
            finished.set()
        assert await asyncio.wait_for(second, timeout=1) == "ok"

    asyncio.run(run())
