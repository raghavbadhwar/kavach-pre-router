import { afterEach, expect, it, vi } from "vitest";
import { assess, codexFrontierDecision } from "../src/lib/kavach/decision";
import { fixtures } from "../src/lib/kavach/fixtures";
import { verify } from "../src/lib/kavach/verifier";
import { requestCodex } from "../src/lib/kavach/codex-frontier";

vi.mock("../src/lib/kavach/codex-frontier", () => ({ requestCodex: vi.fn() }));
const cli = vi.mocked(requestCodex);
const assessment = assess(verify(fixtures.loan).checks);
afterEach(() => { vi.unstubAllEnvs(); vi.resetAllMocks(); });

it("never dispatches a custom matter or an on-prem fixture to Codex", async () => {
  vi.stubEnv("KAVACH_CODEX_DEMO", "true");
  expect(await codexFrontierDecision("ONPREM_ONLY", true, assessment)).toBeNull();
  expect(await codexFrontierDecision("CLOUD_ALLOWED", false, assessment)).toBeNull();
  expect(cli).not.toHaveBeenCalled();
});

it("dispatches one sanitized batch and grounds only valid evidence handles", async () => {
  vi.stubEnv("KAVACH_CODEX_DEMO", "true");
  cli.mockResolvedValue({ value: {
    COVENANT_CONFLICT_REASONING: { recommendation: "HOLD", evidenceIds: ["E4"] },
    EXCEPTION_TRIAGE: { recommendation: "PROCEED", evidenceIds: ["E1"] },
    EVIDENCE_REVIEW: { recommendation: "HOLD", evidenceIds: ["E400"] },
  }, usage: { inputTokens: 100, outputTokens: 50 } });
  const result = await codexFrontierDecision("CLOUD_ALLOWED", true, assessment);
  expect(cli).toHaveBeenCalledOnce();
  expect(cli.mock.calls[0][1]).not.toMatch(/Sharma|ABCDE1234F|45000000|FACILITY_LIMIT/);
  expect(result).toMatchObject({
    transport: "codex-cli", state: "completed",
    tasks: [
      { state: "accepted", opinion: { evidenceIds: ["COVENANT_CAP"] } },
      { state: "accepted", opinion: { contradictsPolicy: true } },
      { state: "abstained" },
    ],
  });
});

it("records an unavailable CLI without overriding the verifier", async () => {
  vi.stubEnv("KAVACH_CODEX_DEMO", "true");
  cli.mockRejectedValue(new Error("CLI failed"));
  expect(await codexFrontierDecision("CLOUD_ALLOWED", true, assessment)).toMatchObject({ state: "unavailable" });
  expect(assessment.disposition).toBe("HOLD");
});
