import { afterEach, expect, it, vi } from "vitest";
import { customInput, runPipeline } from "../src/lib/kavach/pipeline";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

it("keeps custom dossiers on-prem even when legacy hosted advisers are configured", async () => {
  vi.stubEnv("KAVACH_GATEWAY_URL", undefined);
  vi.stubEnv("KAVACH_GATEWAY_SIGNING_KEY_FILE", undefined);
  vi.stubEnv("KAVACH_OLLAMA_PORT", undefined);
  vi.stubEnv("KAVACH_DECIDER_MODE", "hosted");
  vi.stubEnv("KAVACH_ZDR_APPROVED", "true");
  vi.stubEnv("KAVACH_ZDR_CHAT_URL", "https://test-only.invalid/v1/chat/completions");
  vi.stubEnv("KAVACH_ZDR_MODEL", "test-only");
  vi.stubEnv("KAVACH_ZDR_API_KEY", "test-only");
  vi.stubEnv("PERPLEXITY_API_KEY", "test-only");
  const fetcher = vi.fn(async () => new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetcher);

  const custom = customInput("TENDER_BASE=1000000000\nTENDER_BID=942000001\nCLAUSE TENDER_LIMIT 2026-01-01=9420");
  const { result } = await runPipeline(custom, "CLOUD_ALLOWED", "tenant", "session");
  expect(result.vaultProof.residencyMode).toBe("ONPREM_ONLY");
  expect(result.routing.cloudCount).toBe(0);
  expect(result.decision.disposition).toBe("HOLD");
  expect(fetcher).not.toHaveBeenCalled();
});
