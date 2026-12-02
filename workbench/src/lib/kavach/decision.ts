import { z } from "zod";
import { requestCodex } from "./codex-frontier";
import { localEndpoint, requestLocal } from "./ollama";
import type { Residency } from "./schema";
import type { Check } from "./verifier";

const opinion = z.object({
  recommendation: z.enum(["HOLD", "PROCEED", "ABSTAIN"]),
  evidenceIds: z.array(z.string().max(50)).max(5),
}).strict();
type Opinion = z.infer<typeof opinion>;
type Assessment = ReturnType<typeof assess>;
type ModelResult =
  | { state: "accepted"; model: string; opinion: Opinion & { contradictsPolicy: boolean } }
  | { state: "abstained" | "unavailable" | "disabled"; model: string };

export function assess(checks: Check[]) {
  const issues = checks.filter(check => check.status === "exception" || check.status === "rejected");
  const evidence = checks.filter(check => check.citations.length);
  return {
    disposition: issues.length ? "HOLD" as const : "READY_FOR_REVIEW" as const,
    blockingIds: issues.map(check => check.id),
    evidence,
  };
}

export function bindModelOpinion(value: unknown, assessment: Assessment) {
  const parsed = opinion.safeParse(value);
  if (!parsed.success || parsed.data.recommendation === "ABSTAIN" || !parsed.data.evidenceIds.length ||
    new Set(parsed.data.evidenceIds).size !== parsed.data.evidenceIds.length ||
    parsed.data.evidenceIds.some(id => !assessment.evidence.some(check => check.id === id))) return null;
  return { ...parsed.data, contradictsPolicy: parsed.data.recommendation === "PROCEED" && assessment.disposition === "HOLD" };
}

const responseSchema = z.toJSONSchema(opinion);
const prompt = "You are a dossier-review adviser. Choose HOLD if evidence has an exception or rejected item. Choose PROCEED if available evidence has no exceptions. Choose ABSTAIN if unclear. Cite up to five opaque evidence IDs from the list. Return only JSON matching the supplied schema.";

// A closed projection keeps all source text, client-chosen IDs and exact amounts out of inference payloads.
export function projection(assessment: Assessment) {
  const entries = assessment.evidence.slice(0, 60).map((check, index) => ({ check, id: "E" + (index + 1) }));
  return {
    facts: entries.map(({ check, id }) => ({ id, status: check.status, unit: check.unit })),
    issueCount: assessment.blockingIds.length,
    omittedEvidenceCount: assessment.evidence.length - entries.length,
    bind(value: unknown) {
      const parsed = opinion.safeParse(value);
      if (!parsed.success) return null;
      return bindModelOpinion({
        ...parsed.data,
        evidenceIds: parsed.data.evidenceIds.map(id => entries.find(entry => entry.id === id)?.check.id ?? ""),
      }, assessment);
    },
  };
}

export async function localDecision(assessment: Assessment): Promise<ModelResult> {
  const model = process.env.KAVACH_LOCAL_DECISION_MODEL ?? "qwen3:1.7b";
  const endpoint = localEndpoint(model);
  if (!endpoint) return { state: "disabled", model };
  const input = projection(assessment);
  try {
    const value = await requestLocal(endpoint, model, prompt,
      JSON.stringify({ evidence: input.facts, issueCount: input.issueCount, omitted: input.omittedEvidenceCount }), responseSchema, 180);
    const bound = input.bind(value);
    return bound ? { state: "accepted", model, opinion: bound } : { state: "abstained", model };
  } catch {
    return { state: "unavailable", model };
  }
}

const complexTasks = ["COVENANT_CONFLICT_REASONING", "EXCEPTION_TRIAGE", "EVIDENCE_REVIEW"] as const;
const batch = z.object({
  COVENANT_CONFLICT_REASONING: opinion,
  EXCEPTION_TRIAGE: opinion,
  EVIDENCE_REVIEW: opinion,
}).strict();
const batchSchema = z.toJSONSchema(batch);

export async function codexFrontierDecision(mode: Residency, synthetic: boolean, assessment: Assessment) {
  if (!synthetic || mode !== "CLOUD_ALLOWED" || process.env.KAVACH_CODEX_DEMO !== "true") return null;
  const model = process.env.KAVACH_CODEX_MODEL ?? "gpt-6.2-sol";
  if (!/^[a-zA-Z0-9][a-zA-Z0-9.-]{0,79}$/.test(model)) return null;
  const input = projection(assessment);
  const request = prompt + " Give one opinion for each task in the response schema. This projection is synthetic. " +
    "A nonzero issue count warrants HOLD. The evidence IDs are only for citing relevant records.\n" +
    JSON.stringify({ evidence: input.facts, issueCount: input.issueCount, omitted: input.omittedEvidenceCount });
  const trace = { model, transport: "codex-cli" as const, projectedBytes: Buffer.byteLength(request), externalCallAttempts: 1 };
  try {
    const answer = await requestCodex(model, request, batchSchema);
    const parsed = batch.parse(answer.value);
    const tasks = complexTasks.map(task => {
      const bound = input.bind(parsed[task]);
      return bound ? { task, state: "accepted" as const, opinion: bound } : { task, state: "abstained" as const };
    });
    return { ...trace, state: "completed" as const, tasks, usage: answer.usage };
  } catch {
    return { ...trace, state: "unavailable" as const };
  }
}

export async function frontierDecision(mode: Residency, assessment: Assessment) {
  const model = process.env.KAVACH_ZDR_MODEL;
  const url = process.env.KAVACH_ZDR_CHAT_URL;
  const key = process.env.KAVACH_ZDR_API_KEY;
  if (mode !== "CLOUD_ALLOWED" || process.env.KAVACH_ZDR_APPROVED !== "true" || !model || !url || !key) return [];
  const endpoint = URL.parse(url);
  if (!endpoint || endpoint.protocol !== "https:" || endpoint.username || endpoint.password ||
    endpoint.search || endpoint.hash) return [];
  const input = projection(assessment);
  return Promise.all(complexTasks.map(async task => {
    const payload = JSON.stringify({
      model, temperature: 0, max_completion_tokens: 300,
      messages: [{ role: "system", content: prompt }, { role: "user", content: JSON.stringify({
        task, evidence: input.facts, issueCount: input.issueCount, omitted: input.omittedEvidenceCount,
      }) }],
      response_format: { type: "json_schema", json_schema: { name: "dossier_opinion", strict: true, schema: responseSchema } },
    });
    const projectedBytes = Buffer.byteLength(payload);
    let result: ModelResult = { state: "unavailable", model };
    try {
      const response = await fetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + key },
        body: payload, signal: AbortSignal.timeout(12_000), redirect: "error",
      });
      if (response.ok) {
        const content = z.object({ choices: z.array(z.object({ message: z.object({ content: z.string().max(2000) }) })).min(1) })
          .parse(await response.json()).choices[0].message.content;
        const bound = input.bind(JSON.parse(content));
        result = bound ? { state: "accepted", model, opinion: bound } : { state: "abstained", model };
      }
    } catch {
      // A failed attempt is recorded and cannot alter the deterministic disposition.
    }
    return { task, projectedBytes, result };
  }));
}

const score = z.number().min(0).max(1);
const typedAnswer = z.object({
  answers: z.object({ disposition: z.object({
    type: z.literal("choice"), choice: z.enum(["a", "b", "c"]),
    probabilities: z.object({ a: score, b: score, c: score }),
  }) }),
});
type DeciderResult = ModelResult & { projectedBytes: number; probability?: number; transport?: "local" | "hosted" };

export async function perplexityDecision(mode: Residency, assessment: Assessment): Promise<DeciderResult> {
  const transport = process.env.KAVACH_DECIDER_MODE;
  const hosted = transport === "hosted";
  const model = hosted ? "pplx-decider-flash-v1.3" : "pplx-decider-flash-v1.2";
  const key = process.env.PERPLEXITY_API_KEY;
  if ((transport !== "local" && !hosted) ||
    (hosted && (mode !== "CLOUD_ALLOWED" || process.env.KAVACH_ZDR_APPROVED !== "true" || !key))) {
    return { state: "disabled", model, projectedBytes: 0 };
  }
  const input = projection(assessment);
  const payload = JSON.stringify({
    model,
    state: { evidence: input.facts, issueCount: input.issueCount, omittedEvidence: input.omittedEvidenceCount },
    questions: { disposition: { type: "choice",
      instructions: "Classify which disposition the deterministic record warrants. The issue count includes rejected claims. Assess the status fields only.",
      criteria: { a: "Hold because the record contains an exception or rejected claim.",
        b: "Advance to human review because the populated record contains no exceptions or rejected claims.",
        c: "Abstain because the supplied evidence does not support a disposition." },
    } },
  });
  const trace = { model, transport, projectedBytes: hosted ? Buffer.byteLength(payload) : 0 } as const;
  try {
    const response = await fetch(hosted ? "https://api.perplexity.ai/v1/decisions" : "http://127.0.0.1:8080/v1/decisions", {
      method: "POST", redirect: "error", signal: AbortSignal.timeout(12_000),
      headers: { "Content-Type": "application/json", ...(hosted ? { Authorization: "Bearer " + key } : {}) },
      body: payload,
    });
    if (!response.ok) return { ...trace, state: "unavailable" };
    const { choice, probabilities } = typedAnswer.parse(await response.json()).answers.disposition;
    const probability = probabilities[choice];
    const total = Object.values(probabilities).reduce((sum, item) => sum + item, 0);
    if (choice === "c" || probability < 0.75 || Math.abs(total - 1) > 0.01 || probability !== Math.max(...Object.values(probabilities))) {
      return { ...trace, state: "abstained", probability };
    }
    const recommendation = choice === "a" ? "HOLD" : "PROCEED";
    const evidenceIds = assessment.evidence.filter(check => recommendation === "HOLD"
      ? check.status === "exception" || check.status === "rejected"
      : check.status === "verified" || check.status === "computed").slice(0, 5).map(check => check.id);
    const bound = bindModelOpinion({ recommendation, evidenceIds }, assessment);
    return bound ? { ...trace, state: "accepted", opinion: bound, probability } : { ...trace, state: "abstained", probability };
  } catch {
    return { ...trace, state: "unavailable" };
  }
}
