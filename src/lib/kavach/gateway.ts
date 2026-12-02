import { createHmac } from "node:crypto";
import { constants } from "node:fs";
import { open, readFile } from "node:fs/promises";
import { z } from "zod";
import { projection, type assess } from "./decision";
import type { Residency } from "./schema";

type GatewayScope = { tenant: string; matter: string; session: string };
type GatewayClaims = GatewayScope & { policy: Residency; adviser?: true; synthetic?: true };
type GatewayConfig = { base: URL } & ({ key: Buffer } | { token: string });
type GatewayResult = { state: "restored" | "completed" | "unavailable"; attempted: boolean; model: string };

const adviserBackend = z.enum(["local-structured", "local-decider", "synthetic-external"]);
const adviceReply = z.object({
  state: z.enum(["accepted", "abstained", "unavailable", "disabled"]),
  model: z.string().min(1).max(120),
  recommendation: z.enum(["HOLD", "PROCEED"]).optional(),
  evidenceIds: z.array(z.string()).max(5).optional(),
  probability: z.number().min(0).max(1).optional(),
  projectedBytes: z.number().int().nonnegative().optional(),
  transport: z.enum(["local", "hosted"]).optional(),
});
const chatReply = z.object({
  choices: z.array(z.object({ message: z.object({ content: z.string() }) })).length(1),
});
const defaultGatewayModel = "kavach-echo";

export function gatewayConfigured() {
  return process.env.KAVACH_GATEWAY_URL !== undefined || process.env.KAVACH_GATEWAY_SIGNING_KEY_FILE !== undefined;
}

export function airGapped() {
  return process.env.KAVACH_WORKBENCH_PROFILE === "air-gapped";
}

export async function gatewayConfig(): Promise<GatewayConfig | null> {
  const base = URL.parse(process.env.KAVACH_GATEWAY_URL ?? "");
  if (!base || base.protocol !== "http:" || !["127.0.0.1", "[::1]"].includes(base.hostname) ||
    base.username || base.password || base.pathname !== "/" || base.search || base.hash) return null;
  try {
    if (airGapped()) {
      const tokenFile = process.env.KAVACH_GATEWAY_ADVISER_TOKEN_FILE;
      if (!tokenFile) return null;
      const handle = await open(tokenFile, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
      try {
        const metadata = await handle.stat();
        if (!metadata.isFile() || metadata.mode & 0o077 || metadata.size > 2048) return null;
        const token = (await handle.readFile("ascii")).trim();
        return /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token) ? { base, token } : null;
      } finally {
        await handle.close();
      }
    }
    const keyFile = process.env.KAVACH_GATEWAY_SIGNING_KEY_FILE;
    if (!keyFile) return null;
    const key = (await readFile(keyFile, "utf8")).trim();
    return /^[A-Fa-f0-9]{64}$/.test(key) ? { base, key: Buffer.from(key, "hex") } : null;
  } catch {
    return null;
  }
}

const defaultTimeoutMs = 12_000;

function localAdviserTimeoutMs() {
  const value = process.env.KAVACH_LOCAL_ADVISER_TIMEOUT_SECONDS;
  if (!value || !/^\d{1,2}$/.test(value)) return defaultTimeoutMs;
  const seconds = Number(value);
  return seconds >= 1 && seconds <= 60 ? seconds * 1000 : defaultTimeoutMs;
}

function gatewayToken(key: Buffer, claims: GatewayClaims) {
  const header = Buffer.from('{"alg":"HS256","typ":"JWT"}').toString("base64url");
  const payload = Buffer.from(JSON.stringify({
    ...claims, aud: "kavach-gateway", exp: Math.floor(Date.now() / 1000) + 60,
  })).toString("base64url");
  const unsigned = header + "." + payload;
  return unsigned + "." + createHmac("sha256", key).update(unsigned).digest("base64url");
}

async function gatewayRequest(config: GatewayConfig, path: string, claims: GatewayClaims, body: object,
  timeoutMs = defaultTimeoutMs): Promise<unknown> {
  const token = "token" in config ? config.token : gatewayToken(config.key, claims);
  const response = await fetch(new URL(path, config.base), {
    method: "POST", redirect: "error", cache: "no-store", signal: AbortSignal.timeout(timeoutMs),
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("Gateway unavailable.");
  return response.json();
}

export async function sendLocalDossier(
  config: GatewayConfig | null, scope: GatewayScope, content: string, synthetic: boolean,
): Promise<GatewayResult> {
  const model = process.env.KAVACH_GATEWAY_MODEL ?? defaultGatewayModel;
  if (!config || "token" in config || !/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$/.test(model)) {
    return { state: "unavailable", attempted: false, model: defaultGatewayModel };
  }
  try {
    const result = chatReply.parse(await gatewayRequest(config, "/v1/chat/completions", {
      ...scope, policy: "ONPREM_ONLY", ...(synthetic ? { synthetic: true } : {}),
    }, { model, messages: [{ role: "user", content }] }));
    return { state: result.choices[0].message.content === content ? "restored" : "completed", attempted: true, model };
  } catch {
    return { state: "unavailable", attempted: true, model };
  }
}

export async function gatewayAdvice(
  config: GatewayConfig | null, scope: GatewayScope, policy: Residency, synthetic: boolean, assessment: ReturnType<typeof assess>,
) {
  const selected = adviserBackend.safeParse(process.env.KAVACH_ADVISER_MODE);
  const disabled = { state: "disabled" as const, projectedBytes: 0 };
  if (!selected.success) return disabled;
  const backend = selected.data;
  const external = backend === "synthetic-external";
  if (external && (airGapped() || policy !== "CLOUD_ALLOWED" || !synthetic)) return disabled;
  const unavailable = { state: "unavailable" as const, projectedBytes: 0, model: backend, backend };
  if (!config) return unavailable;
  const input = projection(assessment);
  try {
    const reply = adviceReply.parse(await gatewayRequest(config, "/internal/v1/advice", {
      ...scope, policy: external ? "CLOUD_ALLOWED" : "ONPREM_ONLY",
      adviser: true, ...(synthetic ? { synthetic: true } : {}),
    }, { backend, evidence: input.facts, issueCount: input.issueCount, omitted: input.omittedEvidenceCount },
    external ? defaultTimeoutMs : localAdviserTimeoutMs()));
    if (airGapped() && (reply.transport !== "local" || (reply.projectedBytes ?? 0) !== 0)) return unavailable;
    const details = {
      backend, model: reply.model, transport: reply.transport,
      probability: reply.probability, projectedBytes: reply.projectedBytes ?? 0,
    };
    if (reply.state !== "accepted") return { ...details, state: reply.state };
    const opinion = input.bind({ recommendation: reply.recommendation, evidenceIds: reply.evidenceIds });
    return opinion ? { ...details, state: "accepted" as const, opinion } : { ...details, state: "abstained" as const };
  } catch {
    return unavailable;
  }
}
