import { expect, it } from "vitest";
import { digest, issueCertificate } from "../src/lib/kavach/audit";
const record = { inputHash: "abc", vaultProof: { z: 2, a: 1 }, routingTrace: [], deterministicChecks: [], timestamp: "2026-11-23T00:00:00Z", policyVersion: "1" };
it("hashes SHA-256 canonically and detects modified evidence", () => {
  expect(digest("abc")).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  const certificate = issueCertificate(record);
  expect(certificate.sha256).toMatch(/^[a-f0-9]{64}$/);
  expect(issueCertificate({ ...record, vaultProof: { a: 1, z: 2 } }).sha256).toBe(certificate.sha256);
  expect(issueCertificate({ ...record, policyVersion: "2" }).sha256).not.toBe(certificate.sha256);
});
