# Private IP network for one Python SDK script

This Linux example runs a **trusted, single-file Python program** with its own loopback network. It forwards three narrowly defined assistant requests to one host gateway. Use it to guard against accidental direct IP connections, including SDK fallback to an external provider. It does not secure arbitrary hostile code, control the gateway's own network or intercept an agent running elsewhere.

## Run

Use a dedicated client account with a clean Python 3.12 virtual environment, the repository's [locked dependencies](../../requirements.lock), Linux user, PID and network namespaces, and a supported patched `/usr/bin/bwrap`. Use a different operator account for the [gateway](../../docs/assistant.md). Give the client account only its private mode-0600, short-lived, submit-only assistant credential. Keep the human token, signing keys, vault, host configuration and gateway installation out of this account and all mounted runtime directories.

Start the host gateway on IPv4 loopback. From the client checkout run the following commands, replacing the token path with the one provisioned by the operator. Choose only a trusted gateway port. The launcher performs an authenticated model preflight before starting the isolated script.

```sh
.venv/bin/python -m pytest -q examples/isolated_sdk/test_isolation.py
printf '%s\n' 'Repeat this contact exactly: avery.fixture@example.invalid' |
  .venv/bin/python -m examples.isolated_sdk --token-file /private/agent.token \
  --port 3916 examples/isolated_sdk/ask.py
```

The test uses a temporary credential, local gateway and fictional echo provider. An unavailable bubblewrap binary skips the integration tests. Check that the tests actually passed. The launcher has no fallback when isolation fails. Relaunch after credential rotation.

## How it works

1. The bootstrap checks that its network namespace differs from the host and contains only loopback. It binds a new loopback listener on an ephemeral port and sends its file descriptor over a private Unix socket to the host relay.
2. The script receives a random session credential, private base URL and `kavach-private` model name. It runs in isolated Python mode with the virtual environment, Python runtime, system libraries, certificate directory and supplied script mounted read-only. The child has temporary storage and inherited standard input, output and error.
3. The host permits only `GET /v1/models`, `POST /v1/chat/completions` and `POST /v1/responses` with the session credential. It discards incoming headers, supplies the actual agent credential itself and contacts only the preconfigured `127.0.0.1` gateway port. No redirects or environment proxies are followed. The gateway remains responsible for dispatch policy. A cloud-enabled credential may still cause approved cloud requests.
4. Requests are processed serially. Use non-streaming JSON with Content-Length, at most 128 KiB per request and 2 MiB per response. The underlying assistant limits also apply. Only masked assistant answers pass back through the relay. Exiting the program ends the session.

Use only ordinary files, pipes or a trusted terminal for standard streams. Keep credentials, sockets and sensitive files out of the mounted Python directories, including `/usr`, the interpreter installation and the virtual environment. This example does not govern what the script reads, prints or sends in an allowed request. Restrict outbound access on the gateway host independently. The client process and host relay are local to the same machine.
