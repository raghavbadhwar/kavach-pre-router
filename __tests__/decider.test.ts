import { afterEach, expect, it, vi } from "vitest";
import { assess, perplexityDecision } from "../src/lib/kavach/decision";
import { fixtures } from "../src/lib/kavach/fixtures";
import { verify } from "../src/lib/kavach/verifier";

const assessment = assess(verify(fixtures.loan).checks);
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

it("queries Perplexity's typed local endpoint with only coarse state and binds evidence locally", async () => {
  vi.stubEnv("KAVACH_DECIDER_MODE", "local");
  const fetcher = vi.fn(async (_url: string, _init: RequestInit) => Response.json({
    answers: { disposition: { type: "choice", choice: "a", probabilities: { a: 0.94, b: 0.04, c: 0.02 } } },
  }));
  vi.stubGlobal("fetch", fetcher);
  const result = await perplexityDecision("ONPREM_ONLY", assessment);
  expect(result).toMatchObject({ state: "accepted", model: "pplx-decider-flash-v1.2", opinion: { recommendation: "HOLD", contradictsPolicy: false } });
  const [url, init] = fetcher.mock.calls[0];
  expect(url).toBe("http://127.0.0.1:8080/v1/decisions");
  expect(JSON.stringify(init)).not.toMatch(/Sharma|ABCDE1234F|COVENANT_CAP|45000000/);
  expect(init.redirect).toBe("error");
});

it("blocks hosted Decider under ONPREM_ONLY and abstains below the held threshold", async () => {
  vi.stubEnv("KAVACH_DECIDER_MODE", "hosted");
  vi.stubEnv("KAVACH_ZDR_APPROVED", "true");
  vi.stubEnv("PERPLEXITY_API_KEY", "test-only");
  const fetcher = vi.fn(async () => Response.json({
    answers: { disposition: { type: "choice", choice: "a", probabilities: { a: 0.55, b: 0.4, c: 0.05 } } },
  }));
  vi.stubGlobal("fetch", fetcher);
  expect(await perplexityDecision("ONPREM_ONLY", assessment)).toMatchObject({ state: "disabled", projectedBytes: 0 });
  expect(fetcher).not.toHaveBeenCalled();
  expect(await perplexityDecision("CLOUD_ALLOWED", assessment)).toMatchObject({ state: "abstained", model: "pplx-decider-flash-v1.3" });
  expect(fetcher).toHaveBeenCalledOnce();
});
