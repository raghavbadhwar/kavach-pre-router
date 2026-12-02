import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { approvalCredentials, approvalIdentity } from "../../../lib/kavach/approval";
import { digest, issueCertificate } from "../../../lib/kavach/audit";
import { fixtures } from "../../../lib/kavach/fixtures";
import { airGapped } from "../../../lib/kavach/gateway";
import { matterStore } from "../../../lib/kavach/matters";
import { customInput, runPipeline, ttlSeconds } from "../../../lib/kavach/pipeline";
import { runRequest } from "../../../lib/kavach/schema";
export const runtime = "nodejs";

const cookie = "kavach_session";
const actorCredential = { role: z.enum(["analyst", "manager"]), key: z.string().min(1).max(1280) };
const approveRequest = z.object({
  action: z.literal("approve"), matterId: z.uuid(), ...actorCredential,
}).strict();
const assignedRun = runRequest.extend({ assignment: z.object({ key: actorCredential.key, manager: approvalIdentity }).strict().optional() });
const reviewRequest = z.discriminatedUnion("action", [
  z.object({ action: z.literal("queue"), ...actorCredential }).strict(),
  z.object({ action: z.literal("resume"), matterId: z.uuid(), ...actorCredential }).strict(),
]);
let running = 0;
const json = (data: unknown, status = 200) => NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });

function sessionSignature(body: string, sessionKey: Buffer) {
  return createHmac("sha256", sessionKey).update(body).digest("base64url");
}

function readSession(value: string | undefined, now: number, sessionKey: Buffer) {
  const parts = value?.match(/^([0-9a-f-]{36})\.(\d{1,12})\.([A-Za-z0-9_-]{43})$/);
  if (!parts) return null;
  const [, id, expiry, signature] = parts;
  if (Number(expiry) <= now / 1000) return null;
  return timingSafeEqual(Buffer.from(signature), Buffer.from(sessionSignature(id + "." + expiry, sessionKey))) ? id : null;
}

function signedSession(id: string, sessionKey: Buffer) {
  const body = id + "." + (Math.floor(Date.now() / 1000) + ttlSeconds);
  return body + "." + sessionSignature(body, sessionKey);
}

async function readBody(request: NextRequest) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error("Expected a JSON body.");
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 300_000) { await reader.cancel(); throw new Error("Request exceeds 300 KB."); }
    chunks.push(Buffer.from(value));
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8")) as unknown;
}

export async function POST(request: NextRequest) {
  const host = request.headers.get("host") ?? "";
  const origin = request.headers.get("origin");
  if (!/^(?:localhost|127\.0\.0\.1)(?::\d+)?$/.test(host) ||
    (origin && origin !== "http://" + host && origin !== "https://" + host) ||
    request.headers.get("sec-fetch-site") === "cross-site") return json({ error: "Local same-origin access required." }, 403);
  if (!request.headers.get("content-type")?.startsWith("application/json")) return json({ error: "Expected JSON." }, 415);
  let body: unknown;
  try { body = await readBody(request); } catch { return json({ error: "Invalid JSON or request exceeds 300 KB." }, 400); }
  const now = Date.now();
  const profile = process.env.KAVACH_WORKBENCH_PROFILE;
  if (profile !== undefined && profile !== "air-gapped" && profile !== "demo")
    return json({ error: "Invalid workbench profile." }, 503);
  const isolated = airGapped();
  let credentials;
  try { credentials = approvalCredentials(isolated); }
  catch { return json({ error: "Local approval credentials unavailable." }, 503); }
  let store;
  let activeCount;
  try {
    store = matterStore(isolated);
    activeCount = store.count(now);
  } catch {
    return json({ error: "Local workbench state unavailable." }, 503);
  }
  const currentSession = readSession(request.cookies.get(cookie)?.value, now, store.sessionKey);
  const unavailable = () => json({ error: "Matter unavailable or expired." }, 404);

  const review = reviewRequest.safeParse(body);
  if (review.success) {
    if (!isolated || !credentials.named) return unavailable();
    const { role, key, action } = review.data;
    const identity = credentials.identify(role, key);
    if (!identity) return json({ error: "Approval key rejected." }, 403);
    const actor = { role, identity };
    try {
      if (action === "queue") return json({ matters: store.queue(now, actor) });
      return store.update(review.data.matterId, "", now, matter => ({
        response: json({ record: matter.record, approvals: matter.approvals, certificate: matter.certificate ?? null }),
      }), actor) ?? unavailable();
    } catch {
      return json({ error: "Local workbench state unavailable." }, 503);
    }
  }

  const approval = approveRequest.safeParse(body);
  if (approval.success) {
    const { matterId, role, key } = approval.data;
    const identity = credentials.identify(role, key);
    if (!currentSession && (!isolated || !credentials.named || !identity)) return unavailable();
    try {
      return store.update(matterId, currentSession ?? "", now, matter => {
        if (!identity)
          return { response: json({ error: "Approval key rejected." }, 403) };
        if (role === "manager" && !matter.approvals.some(entry => entry.role === "analyst"))
          return { response: json({ error: "Analyst submission required before manager sign-off." }, 409) };
        const changed = !matter.approvals.some(entry => entry.role === role);
        if (changed) {
          matter.approvals.push({ role, identity, at: new Date().toISOString() });
          if (role === "manager") matter.certificate = issueCertificate({ ...matter.record, approvals: [...matter.approvals] });
        }
        return { response: json({ approvals: matter.approvals, certificate: matter.certificate ?? null }), changed };
      }, credentials.named && identity ? { role, identity } : undefined) ?? unavailable();
    } catch {
      return json({ error: "Local workbench state unavailable." }, 503);
    }
  }

  const parsed = assignedRun.safeParse(body);
  if (!parsed.success) return json({ error: "Select a dossier and a valid residency policy." }, 400);
  const capacity = () => json({ error: "Local workbench capacity reached. Try again after an active matter expires." }, 429);
  if (running >= 2 || activeCount >= 40) return capacity();
  const { scenario, mode, custom, assignment } = parsed.data;
  let assigned;
  if (assignment) {
    const analyst = isolated && credentials.named && credentials.identify("analyst", assignment.key);
    if (!analyst || !credentials.known("manager", assignment.manager))
      return json({ error: "Named analyst and manager required." }, 403);
    assigned = { analyst, manager: assignment.manager };
  }
  let input;
  try { input = scenario === "custom" ? customInput(custom ?? "") : fixtures[scenario]; }
  catch (error) { return json({ error: error instanceof Error ? error.message : "Unable to parse dossier." }, 400); }

  const session = currentSession ?? randomUUID();
  running++;
  try {
    const { result, auditRecord } = await runPipeline(input, mode, digest("tenant:" + session), session);
    const pending = issueCertificate(auditRecord);
    const created = Date.now();
    if (!store.add(result.matterId, { session, assigned, record: auditRecord, approvals: [], expires: created + ttlSeconds * 1000 }, created))
      return capacity();
    const response = json({ ...result, provisionalHash: pending.sha256, demoApproval: credentials.demo,
      namedReview: isolated && credentials.named });
    response.cookies.set(cookie, signedSession(session, store.sessionKey), { httpOnly: true, sameSite: "strict", secure: request.nextUrl.protocol === "https:", path: "/", maxAge: ttlSeconds });
    return response;
  } catch (error) {
    if (error instanceof Error && error.message === "Source text contains a reserved vault placeholder.") {
      return json({ error: error.message }, 422);
    }
    return json({ error: "Local verification could not complete." }, 500);
  } finally {
    running--;
  }
}
