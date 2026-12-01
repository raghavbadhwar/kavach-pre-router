# AgentCloak Pre-Router 1.0.0 reference

This kit identifies the publisher’s preview release from 30 November 2026. It contains release metadata and a Docker Compose launcher. The application comes directly from the publisher when you run the pull command. The launcher uses the original image, entry point and bundled configuration. It binds the published port to loopback so you can check it from your own computer.

**Status on 1 December 2026.** The release and platform digests in `release.json` were checked against Docker Hub. The files under `registry/` are the original index and platform manifest responses from Docker Registry. Their raw-byte SHA-256 digests were verified against the release record. They contain image metadata. The authorized internal check also ran the pinned native Linux amd64 image on Docker Engine 29.9.2. The service reported healthy on first start and after a restart with the original secret and volume. The publisher says the preview works through **31 January 2027 UTC**. After that date, the service declines requests and cannot start. A digest preserves the identity of the release and does not extend that date. [Observed command, times and platform digests](../../evaluation/verification.md#authorized-vendor-baseline) · [Publisher listing](https://hub.docker.com/r/agentcloak/agentcloak-pre-router)

## When to use this launcher

Use these steps for an ordinary internal evaluation where the applicable terms permit it. InCountry’s general customer terms limit trial evaluation to assessing suitability and restrict reverse engineering, competitive copying and redistribution of covered services. The independent Kavach gateway uses its own source and separately licensed MaskFlow components. A model’s open-source license covers that component only. [InCountry terms, section 3.5](https://incountry.com/legal/terms-of-service/)

## Start the unmodified reference

Use Docker Desktop on an Apple Silicon Mac or Docker Engine on a supported Linux host, with Docker Compose v2, OpenSSL and curl. Allow Docker at least two CPUs and 4 GiB of memory for the container. Open a terminal in the directory containing `compose.yaml`. Docker uses the pinned multi-platform index to select the architecture of the active Docker engine. Use your local Docker context and native platform defaults.

**1. Generate the conversation secret once.** This is a local random value. No provider API key or customer data is needed for the readiness check. Save this file privately and keep it with the installation. A later restart must reuse the same secret so existing conversation associations survive.

```sh
(
  set -euC
  umask 077
  secret=$(openssl rand -hex 32)
  printf 'AGENTCLOAK_CONVERSATION_SECRET=%s\n' "$secret" > local-agentcloak.env
)
```

If the file already exists, the command exits without replacing it. Continue with the existing file from the same installation.

**2. Pull and start the release.** The named volume stores conversation mappings across restarts. The publisher’s default upstream is OpenAI. This guide only calls the local readiness endpoint.

```sh
docker compose config --quiet
docker compose pull
docker compose up -d
```

**3. Check readiness.** Once the model has loaded, the JSON at the root should contain `"status": "healthy"`. This confirms that the proxy reports ready. End-to-end masking, restoration and provider connectivity require separate evidence.

```sh
curl -fsS --retry 15 --retry-connrefused --retry-delay 2 --max-time 5 http://127.0.0.1:5050/
```

If startup fails, inspect `docker compose ps -a` and `docker compose logs pre-router`. Check the secret, Docker’s memory allocation, port 5050 and the preview date. [InCountry operating guide](https://docs.incountry.com/agentcloak/agentcloak-pre-router/)

**4. Stop the reference.** The named volume and secret are retained for the next start.

```sh
docker compose down
```
