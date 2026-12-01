import json
import unittest

import httpx
from openai import AsyncOpenAI

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.protocol import prepare, restore_response, stream_response


TOKEN = "<KAVACH_0123456789abcdef0123456789abcdef>"
RAW = "TESTA1234A"
CHAT = "/v1/chat/completions"
RESPONSES = "/v1/responses"
EMBEDDINGS = "/v1/embeddings"


def mask(value):
    return value.replace(RAW, TOKEN)


def restore(value):
    return value.replace(TOKEN, RAW)


class ProtocolTests(unittest.TestCase):
    def test_plain_chat_masks_and_restores_text(self):
        request = {
            "model": "kavach-echo",
            "messages": [
                {"role": "system", "content": f"Review {RAW}."},
                {"role": "user", "content": f"Tender #8,412 for {RAW}."},
            ],
            "stream": False,
        }
        masked = prepare(CHAT, request, mask, lambda file_id: file_id)
        self.assertEqual(masked["messages"][0]["content"], f"Review {TOKEN}.")
        self.assertEqual(masked["messages"][1]["content"], f"Tender #8,412 for {TOKEN}.")
        response = {
            "id": "chatcmpl-1",
            "object": "chat.completion",
            "created": 1,
            "model": "kavach-echo",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": masked["messages"][1]["content"]},
                "finish_reason": "stop",
            }],
        }
        restored = restore_response(CHAT, response, restore)
        self.assertEqual(restored["choices"][0]["message"]["content"], request["messages"][1]["content"])
        self.assertIn(TOKEN, response["choices"][0]["message"]["content"])


class StructuredTests(unittest.TestCase):
    def test_chat_tools_file_schema_and_embedded_json(self):
        arguments = json.dumps({RAW: {"contact": RAW}})
        request = {
            "model": "kavach-echo",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": RAW},
                    {"type": "file", "file": {"file_id": "file-auth"}},
                ]},
                {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "lookup", "arguments": arguments},
                }]},
                {"role": "tool", "tool_call_id": "call-1", "content": arguments},
            ],
            "tools": [{"type": "function", "function": {
                "name": "lookup",
                "description": RAW,
                "parameters": {"type": "object", "properties": {RAW: {"type": "string"}}, "required": [RAW]},
            }}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "review", "strict": True, "schema": {"description": RAW, "type": "object"},
            }},
        }
        transformed = prepare(CHAT, request, mask, lambda _: "file-upstream")
        self.assertNotIn(RAW, json.dumps(transformed))
        self.assertEqual(transformed["messages"][0]["content"][1]["file"]["file_id"], "file-upstream")
        self.assertEqual(transformed["tools"][0]["function"]["parameters"]["required"], [TOKEN])
        reply = {"choices": [{"message": transformed["messages"][1]}]}
        restored = restore_response(CHAT, reply, restore)
        restored_arguments = restored["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
        self.assertEqual(restored_arguments, arguments)

    def test_responses_file_and_tool_output(self):
        request = {
            "model": "kavach-echo",
            "instructions": RAW,
            "input": [
                {"role": "user", "content": [
                    {"type": "input_text", "text": RAW},
                    {"type": "input_file", "file_id": "file-auth"},
                ]},
                {"type": "function_call", "name": "lookup", "call_id": "call-1", "arguments": '{"item":"TESTA1234A"}'},
                {"type": "function_call_output", "call_id": "call-1", "output": RAW},
            ],
        }
        transformed = prepare(RESPONSES, request, mask, lambda _: "file-upstream")
        self.assertNotIn(RAW, json.dumps(transformed))
        self.assertEqual(transformed["input"][0]["content"][1]["file_id"], "file-upstream")
        restored = restore_response(RESPONSES, {"output": transformed["input"][1:]}, restore)
        self.assertEqual(restored["output"][1]["output"], RAW)

    def test_responses_accepts_scoped_previous_output_items(self):
        request = {
            "model": "kavach-echo",
            "input": [
                {"type": "message", "role": "assistant", "id": "msg-1", "status": "completed", "content": [
                    {"type": "output_text", "text": RAW, "annotations": [], "logprobs": []},
                ]},
                {"type": "function_call", "name": "lookup", "call_id": "call-1", "id": "fc-1", "status": "completed",
                 "arguments": '{"value":"TESTA1234A"}'},
                {"type": "function_call_output", "call_id": "call-1", "output": [
                    {"type": "input_text", "text": RAW},
                    {"type": "input_file", "file_id": "file-auth"},
                ]},
            ],
        }
        sanitized = prepare(RESPONSES, request, mask, lambda _: "file-upstream")
        self.assertNotIn(RAW, json.dumps(sanitized))
        self.assertEqual(sanitized["input"][2]["output"][1]["file_id"], "file-upstream")

    def test_rejects_unknown_reply_tools_and_duplicate_arguments(self):
        for call in (
            {"type": "custom", "id": "call-1", "custom": {"name": "lookup", "input": TOKEN}},
            {"type": "function", "id": "call-1", "function": {
                "name": "lookup", "arguments": '{"contact":"first","c\\u006fntact":"duplicate"}',
            }},
        ):
            reply = {"choices": [{"message": {"role": "assistant", "tool_calls": [call]}}]}
            with self.subTest(tool_type=call["type"]):
                with self.assertRaises(GatewayError) as raised:
                    restore_response(CHAT, reply, restore)
                self.assertEqual(raised.exception.status, 502)

    def test_rejects_unchecked_fields_and_nontext_embeddings(self):
        for path, data in (
            (CHAT, {"model": "kavach-echo", "messages": [{"role": "user", "content": RAW, "private": RAW}]}),
            (CHAT, {"model": "kavach-echo", "messages": [{"role": "user", "content": RAW}], "metadata": {"a": RAW}}),
            (RESPONSES, {"model": "kavach-echo", "input": RAW, "previous_response_id": "unscoped"}),
            (EMBEDDINGS, {"model": "kavach-echo", "input": [[1234]]}),
        ):
            with self.subTest(path=path, fields=data.keys()), self.assertRaises(GatewayError) as raised:
                prepare(path, data, mask, lambda _: "file-upstream")
            self.assertEqual(raised.exception.status, 400)
        request = {"model": "kavach-echo", "input": [RAW, "neutral"], "encoding_format": "float"}
        self.assertEqual(prepare(EMBEDDINGS, request, mask, str)["input"], [TOKEN, "neutral"])
        reply = {"data": [{"index": 0, "embedding": [0.25, 1.0]}]}
        self.assertEqual(restore_response(EMBEDDINGS, reply, restore), reply)
        with self.assertRaises(GatewayError):
            restore_response(EMBEDDINGS, {"data": [{"index": 0, "embedding": [float("nan")]}]}, restore)


async def provider_events(events):
    for event in events:
        if event == "[DONE]":
            yield "data: [DONE]"
        else:
            if "type" in event:
                yield "event: " + event["type"]
            yield "data: " + json.dumps(event)
        yield ""


async def collect_stream(path, events):
    chunks = []
    async for chunk in stream_response(path, provider_events(events), restore):
        data = next(line[6:] for line in chunk.decode().splitlines() if line.startswith("data: "))
        if data != "[DONE]":
            chunks.append(json.loads(data))
    return chunks


def chat_chunk(delta, finish=None):
    return {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1, "model": "kavach-echo",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_masks_all_text_boundaries(self):
        for split in range(len(TOKEN) + 1):
            with self.subTest(split=split):
                chunks = await collect_stream(CHAT, [
                    chat_chunk({"role": "assistant", "content": "नमस्ते " + TOKEN[:split]}),
                    chat_chunk({"content": TOKEN[split:] + "."}),
                    chat_chunk({}, "stop"),
                    "[DONE]",
                ])
                actual = "".join(chunk["choices"][0]["delta"].get("content", "") for chunk in chunks)
                self.assertEqual(actual, f"नमस्ते {RAW}.")

    async def test_chat_buffers_split_arguments_as_valid_json(self):
        arguments = json.dumps({"contact": TOKEN})
        chunks = await collect_stream(CHAT, [
            chat_chunk({"tool_calls": [
                {"index": 0, "id": "call-1", "type": "function", "function": {"name": "lookup", "arguments": arguments[:21]}}
            ]}),
            chat_chunk({"tool_calls": [{"index": 0, "function": {"arguments": arguments[21:]}}]}),
            chat_chunk({}, "tool_calls"),
            "[DONE]",
        ])
        actual = "".join(
            call.get("function", {}).get("arguments", "")
            for chunk in chunks for call in chunk["choices"][0]["delta"].get("tool_calls", [])
        )
        self.assertEqual(json.loads(actual), {"contact": RAW})

    async def test_strict_sdk_stream_parses_interleaved_parallel_tools(self):
        parts = (json.dumps({"contact": TOKEN}), json.dumps({"contact": TOKEN + " (alternate)"}))

        def call(index, arguments, *, first=False):
            function = {"arguments": arguments}
            entry = {"index": index, "function": function}
            if first:
                entry.update(id=f"call-{index}", type="function")
                function["name"] = ("lookup", "verify")[index]
            return entry

        events = [
            chat_chunk({"role": "assistant", "tool_calls": [call(0, parts[0][:20], first=True)]}),
            chat_chunk({"tool_calls": [call(1, parts[1][:21], first=True)]}),
            chat_chunk({"tool_calls": [call(0, parts[0][20:]), call(1, parts[1][21:])]}),
            chat_chunk({}, "tool_calls"),
            "[DONE]",
        ]

        class GatewayStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                async for chunk in stream_response(CHAT, provider_events(events), restore):
                    yield chunk

        def request(_):
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=GatewayStream())

        tools = [{
            "type": "function",
            "function": {"name": name, "strict": True, "parameters": {
                "type": "object", "properties": {"contact": {"type": "string"}},
                "required": ["contact"], "additionalProperties": False,
            }},
        } for name in ("lookup", "verify")]
        async with AsyncOpenAI(
            base_url="http://127.0.0.1:1/v1", api_key="fictional-key",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(request)),
        ) as api:
            async with api.chat.completions.stream(
                model="kavach-echo", messages=[{"role": "user", "content": "Fictional contact"}], tools=tools,
            ) as stream:
                done_events = [event async for event in stream if event.type == "tool_calls.function.arguments.done"]
                final = await stream.get_final_completion()

        self.assertEqual([event.name for event in done_events], ["lookup", "verify"])
        self.assertEqual([event.parsed_arguments for event in done_events], [
            {"contact": RAW}, {"contact": RAW + " (alternate)"},
        ])
        self.assertEqual([call.function.parsed_arguments for call in final.choices[0].message.tool_calls], [
            {"contact": RAW}, {"contact": RAW + " (alternate)"},
        ])

    async def test_responses_interleaves_text_and_tool_arguments(self):
        arguments = json.dumps({"contact": TOKEN})
        chunks = await collect_stream(RESPONSES, [
            {"type": "response.created", "sequence_number": 0, "response": {"id": "resp-1", "output": []}},
            {"type": "response.output_text.delta", "sequence_number": 1, "item_id": "message-1",
             "output_index": 0, "content_index": 0, "delta": TOKEN[:17]},
            {"type": "response.function_call_arguments.delta", "sequence_number": 2, "item_id": "call-1",
             "output_index": 1, "delta": arguments[:24]},
            {"type": "response.output_text.delta", "sequence_number": 3, "item_id": "message-1",
             "output_index": 0, "content_index": 0, "delta": TOKEN[17:]},
            {"type": "response.function_call_arguments.delta", "sequence_number": 4, "item_id": "call-1",
             "output_index": 1, "delta": arguments[24:]},
            {"type": "response.output_text.done", "sequence_number": 5, "item_id": "message-1",
             "output_index": 0, "content_index": 0, "text": TOKEN},
            {"type": "response.function_call_arguments.done", "sequence_number": 6, "item_id": "call-1",
             "output_index": 1, "arguments": arguments},
            {"type": "response.completed", "sequence_number": 7, "response": {"id": "resp-1", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": TOKEN, "annotations": []}]},
                {"type": "function_call", "name": "lookup", "arguments": arguments},
            ]}},
        ])
        self.assertEqual(
            "".join(chunk["delta"] for chunk in chunks if chunk["type"] == "response.output_text.delta"),
            RAW,
        )
        self.assertEqual(json.loads(
            "".join(chunk["delta"] for chunk in chunks if chunk["type"] == "response.function_call_arguments.delta")
        ), {"contact": RAW})
        self.assertEqual(chunks[-1]["response"]["output"][0]["content"][0]["text"], RAW)
        self.assertEqual([chunk["sequence_number"] for chunk in chunks], list(range(len(chunks))))

    async def test_invalid_or_truncated_stream_is_rejected(self):
        cases = [
            [chat_chunk({"content": TOKEN[:15]}), chat_chunk({}, "stop"), "[DONE]"],
            [chat_chunk({"content": "ordinary text"})],
            [chat_chunk({"tool_calls": [{"index": 0, "type": "function", "id": "call-1",
              "function": {"name": "lookup", "arguments": '{"invalid":'}}]}),
             chat_chunk({}, "tool_calls"), "[DONE]"],
            [chat_chunk({"tool_calls": [{"index": 0, "type": "custom", "id": "call-1",
              "custom": {"name": "lookup", "input": TOKEN}}]}),
             chat_chunk({}, "tool_calls"), "[DONE]"],
        ]
        for events in cases:
            with self.subTest(events=events), self.assertRaises(GatewayError) as raised:
                await collect_stream(CHAT, events)
            self.assertEqual(str(raised.exception), "invalid_upstream")


if __name__ == "__main__":
    unittest.main()
