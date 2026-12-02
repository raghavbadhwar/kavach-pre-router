import { z } from "zod";

const responseBody = z.object({ response: z.string().max(12_000) });

export function localEndpoint(model: string) {
  const port = process.env.KAVACH_OLLAMA_PORT;
  if (!port || !/^\d{2,5}$/.test(port) || Number(port) > 65535 ||
    !/^[a-z0-9_.-]+:[a-z0-9_.-]+$/i.test(model) || /cloud/i.test(model)) return null;
  return "http://127.0.0.1:" + port + "/api/generate";
}

export async function requestLocal(endpoint: string, model: string, system: string, prompt: string, format: object, predictionLimit: number) {
  const response = await fetch(endpoint, {
    method: "POST", redirect: "error", signal: AbortSignal.timeout(20_000),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model, system, prompt, format, stream: false, think: false,
      options: { temperature: 0, num_predict: predictionLimit, num_ctx: 4096 },
    }),
  });
  if (!response.ok) throw new Error("Local inference unavailable.");
  return JSON.parse(responseBody.parse(await response.json()).response) as unknown;
}
