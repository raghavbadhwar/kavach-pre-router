import { spawn, type ChildProcess } from "node:child_process";
import { createHmac, randomBytes, randomUUID } from "node:crypto";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterAll, beforeAll, expect, it } from "vitest";

const signingKey = randomBytes(32);
type Capture = { path: string; authorization?: string; body: Record<string, unknown> };
const requests: Capture[] = [];
const gateway = createServer(async (request, response) => {
  try {
    const chunks = [];
    for await (const chunk of request) chunks.push(Buffer.from(chunk));
    const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    const path = request.url ?? "";
    requests.push({ path, body, authorization: request.headers.authorization });
    response.setHeader("Content-Type", "application/json");
    if (path === "/internal/v1/advice") {
      response.end(JSON.stringify({
        state: "accepted", model: "test-adviser", recommendation: "PROCEED",
        evidenceIds: ["E3"], projectedBytes: 234, transport: "hosted",
      }));
    } else if (path === "/v1/chat/completions") {
      const content = body.messages.at(-1).content;
      if (content.includes("Offline case")) {
        response.statusCode = 503;
        response.end(JSON.stringify({ error: "test-only echo host unavailable" }));
      } else {
        response.end(JSON.stringify({
          id: "test-echo", object: "chat.completion", created: 1, model: "kavach-echo",
          choices: [{ index: 0, message: { role: "assistant", content }, finish_reason: "stop" }],
        }));
      }
    } else {
      response.statusCode = 404;
      response.end(JSON.stringify({ error: "unexpected path" }));
    }
  } catch {
    response.statusCode = 400;
    response.end();
  }
});

let workbench: ChildProcess | undefined;
let scratch: string | undefined;
let endpoint: string;

function listen(server: Server): Promise<number> {
  return new Promise((resolvePort, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolvePort((server.address() as AddressInfo).port));
  });
}

function close(server: Server): Promise<void> {
  return new Promise((resolveClose, reject) => {
    server.close(error => error ? reject(error) : resolveClose());
    server.closeAllConnections();
  });
}

beforeAll(async () => {
  scratch = await mkdtemp(join(tmpdir(), "kavach-workbench-http-"));
  const keyFile = join(scratch, "gateway.key");
  await writeFile(keyFile, signingKey.toString("hex") + "\n", { mode: 0o600 });
  const gatewayPort = await listen(gateway);
  const reservation = createServer();
  const port = await listen(reservation);
  await close(reservation);
  endpoint = "http://127.0.0.1:" + port;
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) =>
    !name.startsWith("KAVACH_") && name !== "NODE_ENV"));
  const built = process.env.KAVACH_TEST_BUILT_WORKBENCH === "1";
  const child = spawn(process.execPath, [resolve("node_modules/next/dist/bin/next"), built ? "start" : "dev",
    "--hostname", "127.0.0.1", "--port", String(port)], {
    env: {
      ...env, NODE_ENV: built ? "production" : "development", NEXT_TELEMETRY_DISABLED: "1",
      KAVACH_GATEWAY_URL: "http://127.0.0.1:" + gatewayPort,
      KAVACH_GATEWAY_SIGNING_KEY_FILE: keyFile,
      KAVACH_ADVISER_MODE: "synthetic-external",
      KAVACH_OLLAMA_PORT: String(gatewayPort), KAVACH_INDIC_MODEL: "qwen3:1.7b", KAVACH_ONPREM_MODEL: "qwen3:1.7b",
      KAVACH_CODEX_DEMO: "true", KAVACH_CODEX_BIN: join(scratch, "unavailable-codex"),
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  workbench = child;
  let output = "";
  child.stdout?.on("data", data => { output += data; });
  child.stderr?.on("data", data => { output += data; });
  const deadline = Date.now() + 50_000;
  while (Date.now() < deadline && child.exitCode === null) {
    try {
      const response = await fetch(endpoint + "/", { signal: AbortSignal.timeout(1000) });
      if (response.ok) {
        await response.body?.cancel();
        return;
      }
    } catch {
      // The child is still starting.
    }
    await new Promise(resolveDelay => setTimeout(resolveDelay, 150));
  }
  throw new Error("Workbench HTTP server unavailable.\n" + output);
}, 55_000);

afterAll(async () => {
  if (workbench && workbench.exitCode === null && workbench.signalCode === null) {
    await new Promise<void>(resolveExit => {
      workbench!.once("exit", () => resolveExit());
      workbench!.kill("SIGTERM");
    });
  }
  if (gateway.listening) await close(gateway);
  if (scratch) await rm(scratch, { recursive: true });
});

async function submit(body: object, cookie?: string) {
  const response = await fetch(endpoint + "/api/verify-dossier", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(cookie ? { Cookie: cookie } : {}) },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(20_000),
  });
  return { response, body: await response.json(), cookie: response.headers.get("set-cookie")?.split(";")[0] };
}

function claims(call: Capture) {
  const [header, payload, signature] = call.authorization!.replace(/^Bearer /, "").split(".");
  expect(JSON.parse(Buffer.from(header, "base64url").toString("utf8"))).toMatchObject({ alg: "HS256" });
  expect(signature).toBe(createHmac("sha256", signingKey).update(header + "." + payload).digest("base64url"));
  const result = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  expect(result).toMatchObject({ aud: "kavach-gateway", exp: expect.any(Number) });
  expect(result.exp).toBeGreaterThan(Date.now() / 1000);
  expect(result.exp).toBeLessThanOrEqual(Math.floor(Date.now() / 1000) + 1800);
  return result;
}

it("reviews File #8,412 through the signed local gateway with models disabled and releases its audit in role order", async () => {
  const start = requests.length;
  const run = await submit({ scenario: "tender-8412" });
  expect(run.response.status).toBe(200);
  expect(run.body.title).toContain("File #8,412");
  expect(run.body.gateway).toMatchObject({ state: "restored", model: "kavach-echo" });
  expect(run.body.checks).toEqual(expect.arrayContaining([
    expect.objectContaining({ id: "TENDER_ALLOWED", computed: "942000000", unit: "rupees" }),
    expect.objectContaining({ id: "TENDER_EXCESS", computed: "178000000", unit: "rupees", status: "exception" }),
  ]));
  expect(run.body.decision.disposition).toBe("HOLD");
  expect(run.body.raw.some((doc: { pages: { quote: string }[][] }) =>
    doc.pages.some(lines => lines.some(line => line.quote.includes("tender8412@example.invalid"))))).toBe(true);

  const calls = requests.slice(start);
  expect(calls.map(call => call.path)).toEqual(["/v1/chat/completions"]);
  expect(calls[0].body.model).toBe("kavach-echo");
  expect(JSON.stringify(calls[0].body)).toContain("tender8412@example.invalid");
  expect(claims(calls[0])).toMatchObject({ policy: "ONPREM_ONLY", synthetic: true, matter: run.body.matterId });
  expect(run.response.headers.get("set-cookie")).toContain("HttpOnly");
  expect(run.cookie).toBeDefined();

  const approve = (role: "manager" | "analyst", cookie?: string) =>
    submit({ action: "approve", matterId: run.body.matterId, role, key: role + "-demo" }, cookie);
  expect((await approve("manager", run.cookie)).response.status).toBe(409);
  expect((await approve("analyst", run.cookie!.replace(/.$/, c => c === "A" ? "B" : "A"))).response.status).toBe(404);
  expect((await approve("analyst", run.cookie)).response.status).toBe(200);
  const released = await approve("manager", run.cookie);
  expect(released.response.status).toBe(200);
  expect(released.body.certificate.record.approvals.map((entry: { role: string }) => entry.role)).toEqual(["analyst", "manager"]);
  expect(released.body.certificate.record.deterministicChecks.decision.disposition).toBe("HOLD");
  expect(JSON.stringify(released.body.certificate)).not.toMatch(/tender8412@example\.invalid|ZZZPZ4571Q|TENDER_BASE=/);
}, 30_000);

it("opens one synthetic external advice call using the closed projection and keeps the deterministic hold", async () => {
  const start = requests.length;
  const run = await submit({ scenario: "tender-8412", mode: "CLOUD_ALLOWED" });
  expect(run.response.status).toBe(200);
  expect(run.body.adviser).toMatchObject({
    state: "accepted", opinion: { recommendation: "PROCEED", contradictsPolicy: true },
  });
  expect(run.body.decision.disposition).toBe("HOLD");
  expect(run.body.codex).toBeNull();
  const calls = requests.slice(start);
  expect(calls.map(call => call.path)).toEqual(["/v1/chat/completions", "/internal/v1/advice"]);
  const [chat, advice] = calls.map(claims);
  expect(chat.policy).toBe("ONPREM_ONLY");
  expect(advice).toMatchObject({ policy: "CLOUD_ALLOWED", adviser: true, synthetic: true, tenant: chat.tenant, session: chat.session, matter: chat.matter });
  expect(calls[1].body).toEqual({
    backend: "synthetic-external",
    evidence: [
      { id: "E1", status: "computed", unit: "basis points" },
      { id: "E2", status: "computed", unit: "rupees" },
      { id: "E3", status: "exception", unit: "rupees" },
    ],
    issueCount: 1,
    omitted: 0,
  });
}, 30_000);

it("keeps a custom tender local when the gateway is unavailable and derives tenant and session from a signed cookie", async () => {
  const start = requests.length;
  const fakeSession = randomUUID();
  const input = {
    scenario: "custom", mode: "CLOUD_ALLOWED",
    custom: [
      "Offline case", "TENDER_BASE=1000000000", "TENDER_BID=942000001",
      "CLAUSE TENDER_LIMIT 2026-01-01=9420",
    ].join("\n"),
  };
  const run = await submit(input, "kavach_session=" + fakeSession);
  expect(run.response.status).toBe(200);
  expect(run.body.gateway.state).toBe("unavailable");
  expect(run.body.adviser.state).toBe("disabled");
  expect(run.body.checks.find((check: { id: string }) => check.id === "TENDER_EXCESS")).toMatchObject({ computed: "1" });
  expect(run.body.decision.disposition).toBe("HOLD");
  const again = await submit(input, run.cookie);
  expect(again.response.status).toBe(200);
  const calls = requests.slice(start);
  expect(calls.map(call => call.path)).toEqual(["/v1/chat/completions", "/v1/chat/completions"]);
  const [first, second] = calls.map(claims);
  expect(first.policy).toBe("ONPREM_ONLY");
  expect(first.session).not.toBe(fakeSession);
  expect(first.synthetic).toBeUndefined();
  expect(second).toMatchObject({ tenant: first.tenant, session: first.session });
  expect(second.matter).not.toBe(first.matter);
}, 30_000);

it("rejects unknown residency and caller-supplied scope before any dispatch", async () => {
  const start = requests.length;
  expect((await submit({ scenario: "tender-8412", mode: "UNKNOWN" })).response.status).toBe(400);
  expect((await submit({ scenario: "loan", mode: "ONPREM_ONLY", tenant: "untrusted" })).response.status).toBe(400);
  expect(requests.slice(start)).toEqual([]);
});

function tenderDocuments() {
  return [
    { id: "estimate", title: "Cost estimate", pages: [["TENDER_BASE=1000000000"]] },
    { id: "bid", title: "Bid submission", pages: [["TENDER_BID=1120000000"]] },
    { id: "earlier", title: "Earlier circular", pages: [["CLAUSE TENDER_LIMIT 2025-01-01=9500 VALID_THROUGH 2026-07-31"]] },
    { id: "current", title: "Updated circular", pages: [["CLAUSE TENDER_LIMIT 2026-08-01=9420 SUPERSEDES earlier VALID_THROUGH 2026-12-31"]] },
  ];
}

it.each([
  { label: "prior rule before supersession", asOf: "2026-07-31", want: { computed: "170000000", status: "exception" } },
  { label: "expired current rule", asOf: "2027-01-01", want: { status: "rejected" } },
  { label: "missing cost source", asOf: "2026-11-23", omit: "estimate", want: { status: "rejected" } },
  { label: "ambiguous effective rules", asOf: "2026-11-23", competing: true, want: { status: "rejected" } },
])("keeps the tender disposition on hold for $label at the HTTP entry point", async fixture => {
  const documents = tenderDocuments().filter(doc => doc.id !== fixture.omit);
  if (fixture.competing) {
    documents.push({ id: "competing", title: "Competing circular", pages: [["CLAUSE TENDER_LIMIT 2026-10-01=9300"]] });
  }
  const run = await submit({
    scenario: "custom",
    custom: JSON.stringify({ title: "Synthetic rule review", asOf: fixture.asOf, documents }),
  });
  expect(run.response.status).toBe(200);
  expect(run.body.checks.find((check: { id: string }) => check.id === "TENDER_EXCESS")).toMatchObject(fixture.want);
  expect(run.body.decision.disposition).toBe("HOLD");
});
