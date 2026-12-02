import { createHash } from "node:crypto";

export const digest = (text: string) => createHash("sha256").update(text, "utf8").digest("hex");

export function canonical(value: unknown): string {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value !== null && typeof value === "object") {
    const fields = Object.entries(value).filter(([, item]) => item !== undefined).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0);
    return "{" + fields.map(([key, item]) => JSON.stringify(key) + ":" + canonical(item)).join(",") + "}";
  }
  return JSON.stringify(value) ?? "null";
}

export type AuditRecord = {
  inputHash: string;
  vaultProof: unknown;
  routingTrace: unknown;
  deterministicChecks: unknown;
  timestamp: string;
  policyVersion: string;
  approvals?: unknown;
  outputHash?: string;
  matterId?: string;
};
export function issueCertificate(record: AuditRecord) {
  return { algorithm: "SHA-256" as const, sha256: digest(canonical(record)), record };
}
