import { randomUUID } from "node:crypto";
import { canonical, digest, issueCertificate } from "./audit";
import { assess, codexFrontierDecision, frontierDecision, localDecision, perplexityDecision } from "./decision";
import { fixtures } from "./fixtures";
import { airGapped, gatewayAdvice, gatewayConfig, gatewayConfigured, sendLocalDossier } from "./gateway";
import { executeLocalRoutes, planRoutes } from "./router";
import { dossier, type Dossier, type Residency } from "./schema";
import { createVault } from "./vault";
import { verify } from "./verifier";

export const policyVersion = "KAVACH-1.1";
export const ttlSeconds = 1800;
export type Approval = { role: "analyst" | "manager"; identity: string; at: string };

export function customInput(input: string): Dossier {
  if (input.trimStart().startsWith("{")) {
    let parsed: unknown;
    try { parsed = JSON.parse(input); } catch { throw new Error("Custom dossier JSON is malformed."); }
    const result = dossier.safeParse(parsed);
    if (!result.success) throw new Error("Custom dossier JSON does not match the supported schema.");
    return result.data;
  }
  const documents = input.trim().split(/^---\s*$/m).map((document, i) => ({
    id: "custom-" + (i + 1), title: "Source document " + (i + 1),
    pages: document.trim().split("\f").map(page => page.split(/\r?\n/).map(line => line === "" ? " " : line)),
  }));
  const result = dossier.safeParse({ title: "Custom dossier", asOf: new Date().toISOString().slice(0, 10), documents });
  if (!input.trim() || !result.success) throw new Error("Provide text within the document limits or a valid structured JSON dossier.");
  return result.data;
}

async function legacyAdvice(mode: Residency, synthetic: boolean, assessment: ReturnType<typeof assess>) {
  const [frontier, decider] = await Promise.all([
    (async () => {
      const codex = await codexFrontierDecision(mode, synthetic, assessment);
      return { codex, cloud: codex ? [] : await frontierDecision(mode, assessment) };
    })(),
    perplexityDecision(mode, assessment),
  ]);
  const local = decider.state === "accepted" ? null : await localDecision(assessment);
  return { ...frontier, decider, local };
}

export async function runPipeline(input: Dossier, mode: Residency, tenantId: string, sessionId: string) {
  const matterId = randomUUID();
  const synthetic = Object.values(fixtures).includes(input);
  const isolated = airGapped();
  const residencyMode = synthetic && !isolated ? mode : "ONPREM_ONLY";
  const scope = { tenantId, matterId, sessionId, ttlSeconds };
  const vault = createVault(scope, Date.now(), input.entities);
  const raw = input.documents.map(doc => ({
    ...doc, maskedTitle: vault.mask(doc.title),
    pages: doc.pages.map(page => page.map(quote => {
      const parts: { value: string; token: string }[] = [];
      const masked = vault.mask(quote, (value, token) => parts.push({ value, token }));
      return { quote, masked, parts };
    })),
  }));
  const maskedTitle = vault.mask(input.title);
  const maskedPayload = raw.map(doc => ({
    id: doc.id, title: doc.maskedTitle, pages: doc.pages.map(page => page.map(line => line.masked)),
  }));
  const routing = planRoutes(residencyMode, Buffer.byteLength(canonical(maskedPayload)));
  const { checks } = verify(input);
  const assessment = assess(checks);
  const integrated = isolated || gatewayConfigured();
  const config = integrated ? await gatewayConfig() : null;
  const gatewayScope = { tenant: tenantId, matter: matterId, session: sessionId };
  const gateway = integrated && !isolated ? await sendLocalDossier(config, gatewayScope,
    input === fixtures["tender-8412"] ? canonical(input) :
      canonical(maskedPayload.map(({ title, pages }) => ({ title, pages }))), synthetic) : null;
  const adviser = isolated || (gateway && gateway.state !== "unavailable")
    ? await gatewayAdvice(config, gatewayScope, residencyMode, synthetic, assessment)
    : { state: "disabled" as const, projectedBytes: 0 };
  const localRoutes = integrated
    ? { tier: routing.tasks[0].model, model: null, assigned: routing.tasks.length - routing.cloudCount,
      executed: 0, omittedCharacters: 0, state: "disabled" as const }
    : await executeLocalRoutes(routing, maskedPayload.flatMap(doc => doc.pages.flat()).join("\n"));
  const { codex, cloud, decider, local } = integrated
    ? { codex: null, cloud: [], decider: { state: "disabled" as const, model: "gateway-adapter", projectedBytes: 0 }, local: null }
    : await legacyAdvice(residencyMode, synthetic, assessment);
  const projectedExternalBytesAttempted = cloud.reduce((total, item) => total + item.projectedBytes,
    decider.projectedBytes + (codex?.projectedBytes ?? 0) + adviser.projectedBytes);
  const vaultProof = {
    rawBytesSentExternal: 0, piiEntitiesMaskedCount: vault.count, residencyMode,
    maskedPayload, projectedExternalBytesAttempted,
  };
  const restoredNames = input.entities.filter(entity => entity.kind !== "MNPI").map(entity => ({
    kind: entity.kind, name: vault.resolve(scope, vault.mask(entity.value)),
  }));
  const issuedAt = new Date().toISOString();
  const { evidence: _source, ...decision } = assessment;
  const result = {
    matterId, title: vault.resolve(scope, maskedTitle), asOf: input.asOf,
    raw, vaultProof, routing, checks, decision, local, cloud, codex, decider, localRoutes, gateway, adviser, restoredNames,
    bytes: Buffer.byteLength(canonical(input)),
    draftClaims: input.claims.map(claim => ({ id: claim.id, quote: claim.source.quote })),
    synthetic,
    issuedAt,
  };
  const documentOrdinals = new Map(input.documents.map((doc, index) => [doc.id, index + 1]));
  const auditChecks = checks.map(({ id, status, unit, computed, claimed, citations }, index) => ({
    id: synthetic ? id : "C" + (index + 1), status, unit,
    ...(synthetic ? { computed, claimed } : {}),
    citations: citations.map(({ doc, page, line }) => ({ document: documentOrdinals.get(doc), page, line })),
  }));
  const auditRecord = {
    inputHash: digest(canonical(input)),
    vaultProof: { piiEntitiesMaskedCount: vault.count, residencyMode, projectedExternalBytesAttempted },
    routingTrace: {
      gateway: gateway && { state: gateway.state, attempted: gateway.attempted },
      adviser: adviser.state, localRoutes: { state: localRoutes.state, executed: localRoutes.executed },
      local: local?.state, cloud: cloud.map(({ result }) => result.state), codex: codex?.state, decider: decider.state,
    },
    deterministicChecks: { checks: auditChecks, decision: {
      disposition: decision.disposition,
      blockingIds: auditChecks.filter(({ status }) => status === "exception" || status === "rejected").map(({ id }) => id),
    } },
    outputHash: digest(canonical({ title: result.title, restoredNames, checks, decision })),
    matterId, timestamp: issuedAt, policyVersion,
  };
  return { result, auditRecord };
}

export type RunResult = Awaited<ReturnType<typeof runPipeline>>["result"];
export type Certificate = ReturnType<typeof issueCertificate>;
