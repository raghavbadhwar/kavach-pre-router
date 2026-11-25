import { randomUUID } from "node:crypto";
import { canonical, digest, issueCertificate } from "./audit";
import { assess, codexFrontierDecision, frontierDecision, localDecision, perplexityDecision } from "./decision";
import { fixtures } from "./fixtures";
import { executeLocalRoutes, planRoutes } from "./router";
import { dossier, type Dossier, type Residency } from "./schema";
import { createVault } from "./vault";
import { verify } from "./verifier";

export const policyVersion = "KAVACH-1.0";
export const ttlSeconds = 1800;
export type Approval = { role: "analyst" | "manager"; identity: string; at: string };

export function customInput(input: string): Dossier {
  if (input.trimStart().startsWith("{")) {
    let parsed: unknown;
    try { parsed = JSON.parse(input); } catch { throw new Error("Custom dossier JSON is malformed."); }
    const result = dossier.safeParse(parsed);
    if (!result.success) throw new Error(result.error.issues.slice(0, 3).map(issue => issue.path.join(".") + " · " + issue.message).join(" / "));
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

export async function runPipeline(input: Dossier, mode: Residency, tenantId: string, sessionId: string) {
  const matterId = randomUUID();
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
  const routing = planRoutes(mode, Buffer.byteLength(canonical(maskedPayload)));
  const localRoutes = await executeLocalRoutes(routing, maskedPayload.flatMap(doc => doc.pages.flat()).join("\n"));
  const { checks } = verify(input);
  const assessment = assess(checks);
  const synthetic = input === fixtures.loan || input === fixtures.tender;
  const [frontier, decider] = await Promise.all([
    (async () => {
      const codex = await codexFrontierDecision(mode, synthetic, assessment);
      return { codex, cloud: codex ? [] : await frontierDecision(mode, assessment) };
    })(),
    perplexityDecision(mode, assessment),
  ]);
  const { codex, cloud } = frontier;
  const local = decider.state === "accepted" ? null : await localDecision(assessment);
  const vaultProof = {
    rawBytesSentExternal: 0, piiEntitiesMaskedCount: vault.count, residencyMode: mode,
    maskedPayload, projectedExternalBytesAttempted: cloud.reduce((n, item) => n + item.projectedBytes, decider.projectedBytes + (codex?.projectedBytes ?? 0)),
  };
  const restoredNames = input.entities.filter(entity => entity.kind !== "MNPI").map(entity => ({
    kind: entity.kind, name: vault.resolve(scope, vault.mask(entity.value)),
  }));
  const issuedAt = new Date().toISOString();
  const { evidence: _source, ...decision } = assessment;
  const result = {
    matterId, title: vault.resolve(scope, maskedTitle), asOf: input.asOf,
    raw, vaultProof, routing, checks, decision, local, cloud, codex, decider, localRoutes, restoredNames,
    bytes: Buffer.byteLength(canonical(input)),
    draftClaims: input.claims.map(claim => ({ id: claim.id, quote: claim.source.quote })),
    synthetic,
    issuedAt,
  };
  const auditRecord = {
    inputHash: digest(canonical(input)), vaultProof, routingTrace: { ...routing, local, cloud, codex, decider, localRoutes },
    deterministicChecks: { checks, decision }, outputHash: digest(canonical({ title: result.title, restoredNames, checks, decision })),
    matterId, timestamp: issuedAt, policyVersion,
  };
  return { result, auditRecord };
}

export type RunResult = Awaited<ReturnType<typeof runPipeline>>["result"];
export type Certificate = ReturnType<typeof issueCertificate>;
