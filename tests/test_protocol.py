import unittest

from kavach_prerouter.protocol import prepare, restore_response


TOKEN = "<KAVACH_0123456789abcdef0123456789abcdef>"
RAW = "TESTA1234A"
CHAT = "/v1/chat/completions"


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


if __name__ == "__main__":
    unittest.main()
