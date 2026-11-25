import { expect, it } from "vitest";
import { planRoutes } from "../src/lib/kavach/router";
it("keeps every task on-prem under the stricter policy", () => {
  const plan = planRoutes("ONPREM_ONLY", 2000);
  expect(plan.tasks.every(task => task.model === "LOCAL_ONPREM_32B")).toBe(true);
  expect(plan.cloudCount).toBe(0);
});
it("allocates 17 of 20 task types locally and derives its savings", () => {
  const plan = planRoutes("CLOUD_ALLOWED", 2000);
  expect(plan.tasks).toHaveLength(20);
  expect(plan.cloudCount).toBe(3);
  expect(plan.savingsPaise).toBe(plan.baselinePaise - plan.routedPaise);
});

it("sends the assigned local task batch to loopback, with no cloud tasks in the body", async () => {
  const { vi } = await import("vitest");
  const { executeLocalRoutes } = await import("../src/lib/kavach/router");
  const plan = planRoutes("CLOUD_ALLOWED", 2000);
  const fetcher = vi.fn(async (_url: string, _request: RequestInit) => Response.json({
    response: JSON.stringify(Object.fromEntries(plan.tasks.filter(task => task.model === "LOCAL_INDIC_SMALL").map(task => [task.kind, "REVIEW"]))),
  }));
  vi.stubGlobal("fetch", fetcher);
  vi.stubEnv("KAVACH_OLLAMA_PORT", "11439");
  vi.stubEnv("KAVACH_INDIC_MODEL", "qwen3:1.7b");
  try {
    const trace = await executeLocalRoutes(plan, "[PAN_1]");
    expect(trace).toMatchObject({ state: "completed", assigned: 17, executed: 17 });
    const [url, request] = fetcher.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:11439/api/generate");
    expect(request.body).not.toContain("COVENANT_CONFLICT_REASONING");
    expect(request.body).toContain("[PAN_1]");
    expect(request.redirect).toBe("error");
  } finally {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  }
});
