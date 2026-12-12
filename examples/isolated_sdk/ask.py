"""Use the assistant through the private loopback relay."""
import os
import sys

from openai import OpenAI

if __name__ == "__main__":
    with OpenAI(base_url=os.environ["OPENAI_BASE_URL"], max_retries=0) as client:
        response = client.responses.create(model=os.environ["OPENAI_MODEL"], input=sys.stdin.read())
        print(response.output_text)
