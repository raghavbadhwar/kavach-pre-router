import { afterEach, expect, it, vi } from "vitest";
import { gatewayAdvice } from "../src/lib/kavach/gateway";
import { assess } from "../src/lib/kavach/decision";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it.each([
  ["local-decider", "45", 45_000],
  ["local-structured", "60", 60_000],
  ["local-decider", "61", 12_000],
  ["local-decider", "invalid", 12_000],
  ["synthetic-external", "45", 12_000],
])("applies the configured deadline to %s with value %s", async (backend, setting, expected) => {
  vi.stubEnv("KAVACH_ADVISER_MODE", String(backend));
  vi.stubEnv("KAVACH_LOCAL_ADVISER_TIMEOUT_SECONDS", String(setting));
  const timeout = vi.spyOn(AbortSignal, "timeout");
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ model: "fixture", state: "abstained" })));
  await gatewayAdvice({ base: new URL("http://127.0.0.1:3199"), key: Buffer.alloc(32) },
    { tenant: "fixture", matter: "review", session: "one" }, "CLOUD_ALLOWED", true, assess([]));
  expect(timeout).toHaveBeenCalledWith(expected);
});
