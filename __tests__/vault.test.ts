import { describe, expect, it } from "vitest";
import { createVault } from "../src/lib/kavach/vault";
const scope = { tenantId: "a", matterId: "loan", sessionId: "session", ttlSeconds: 20 };
describe("local vault", () => {
  it("masks Indian IDs, validates cards and reverses exact text under the issuing scope", () => {
    const input = "Contact: Rajesh Sharma\nPAN: ABCDE1234F\nAadhaar: 4821-9012-3344\nCard: 4111 1111 1111 1111\nInvalid: 4111 1111 1111 1112";
    const vault = createVault(scope, 1000);
    const masked = vault.mask(input);
    for (const token of ["PERSON", "PAN", "AADHAAR", "CARD"]) expect(masked).toContain("[" + token + "_1]");
    expect(masked).toContain("4111 1111 1111 1112");
    expect(vault.resolve(scope, masked, 1001)).toBe(input);
    for (const [field, value] of [["tenantId", "b"], ["matterId", "other"], ["sessionId", "other"], ["ttlSeconds", 21]]) {
      expect(() => vault.resolve({ ...scope, [field]: value }, masked, 1001)).toThrow();
    }
    expect(() => vault.resolve(scope, masked, 21000)).toThrow();
  });
  it("rejects pre-existing tokens so raw text cannot impersonate issued placeholders", () => {
    expect(() => createVault(scope).mask("[PAN_1]")).toThrow();
  });
});
