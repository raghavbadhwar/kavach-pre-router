import json

import pytest

from kavach_prerouter.errors import GatewayError
from kavach_prerouter.protocol import CHAT
from kavach_prerouter.review import Wire, json_bytes
from kavach_prerouter.task_result import projected_answer, verified_reply


def chat_reply(text, reason="stop"):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": reason}]}


@pytest.mark.parametrize(("task", "facts", "expected"), [
    ("affordability", {"currency": "INR", "monthly_income": 95, "existing_payment": 32, "proposed_payment": 80},
     {"currency": "INR", "total_payment": 112, "remaining_income": -17}),
    ("deadline", {"filing_date": "2028-02-28", "deadline_date": "2028-03-01"}, {"days_until_deadline": 2}),
    ("schedule", {"appointment_date": "2028-03-01", "start_time": "23:30", "duration_minutes": 45},
     {"appointment_date": "2028-03-01", "end_time": "00:15"}),
])
def test_arithmetic_uses_only_authorized_wire_facts(task, facts, expected):
    wire = Wire("application/json", json_bytes({"messages": [{"role": "user", "content": json.dumps(facts)}]}))
    calculated = projected_answer(task, wire, CHAT)
    assert calculated == expected
    wrong = verified_reply(chat_reply('{"wrong":1}'), CHAT, task, calculated, str)
    assert wrong["kavach_verification"]["state"] == "locally_corrected"
    assert json.loads(wrong["choices"][0]["message"]["content"]) == expected
    correct = verified_reply(chat_reply(json.dumps(expected)), CHAT, task, calculated, str)
    assert correct["kavach_verification"]["state"] == "model_confirmed"


def test_refusals_incomplete_and_mistyped_answers_do_not_earn_confirmation():
    for response in [chat_reply("", "length"), chat_reply(""), chat_reply("{}", "tool_calls")]:
        with pytest.raises(GatewayError):
            verified_reply(response, CHAT, "deadline", {"days_until_deadline": 1}, str)
    for text in ['{"days_until_deadline":true}', '{"days_until_deadline":0,"days_until_deadline":1}']:
        result = verified_reply(chat_reply(text), CHAT, "deadline", {"days_until_deadline": 1}, str)
        assert result["kavach_verification"]["state"] == "locally_corrected"
