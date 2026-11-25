import { execFile } from "node:child_process";
import { mkdtemp, mkdir, rm, symlink, writeFile } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";
import { z } from "zod";

const eventSchema = z.object({
  type: z.string(),
  item: z.object({ type: z.string(), text: z.string().optional() }).optional(),
  usage: z.object({ input_tokens: z.number().int().nonnegative(), output_tokens: z.number().int().nonnegative() }).optional(),
});

export async function requestCodex(model: string, prompt: string, schema: object) {
  const workspace = await mkdtemp(join(tmpdir(), "kavach-frontier-"));
  try {
    const client = join(workspace, "client");
    const work = join(workspace, "work");
    await Promise.all([mkdir(client, { mode: 0o700 }), mkdir(work, { mode: 0o700 })]);
    const schemaPath = join(work, "schema.json");
    await Promise.all([
      symlink(join(homedir(), ".codex", "auth.json"), join(client, "auth.json")),
      writeFile(schemaPath, JSON.stringify(schema), { mode: 0o600 }),
    ]);
    const output = await new Promise<string>((resolve, reject) => {
      const child = execFile(process.env.KAVACH_CODEX_BIN ?? "codex", [
        "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
        "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "plugins", "--disable", "hooks",
        "--disable", "multi_agent", "--disable", "skill_search", "--enable", "skip_host_skill_discovery",
        "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0", "-c", 'model_reasoning_effort="low"',
        "-c", "suppress_unstable_features_warning=true", "--model", model, "--output-schema", schemaPath, "--json", "-",
      ], {
        cwd: work, timeout: 45_000, maxBuffer: 512_000,
        env: { NODE_ENV: process.env.NODE_ENV, PATH: process.env.PATH, HOME: homedir(), CODEX_HOME: client },
      }, (error, stdout) => error ? reject(new Error("Codex CLI did not complete.")) : resolve(stdout));
      child.stdin?.on("error", reject);
      child.stdin?.end(prompt);
    });
    const events = output.trim().split("\n").map(line => eventSchema.parse(JSON.parse(line)));
    const messages = events.filter(event => event.type === "item.completed" && event.item?.type === "agent_message");
    const completed = events.find(event => event.type === "turn.completed")?.usage;
    if (!completed || messages.length !== 1 || !messages[0].item?.text ||
      events.some(event => event.item && !["agent_message", "reasoning"].includes(event.item.type))) {
      throw new Error("Codex CLI returned unexpected events.");
    }
    return {
      value: JSON.parse(messages[0].item.text) as unknown,
      usage: { inputTokens: completed.input_tokens, outputTokens: completed.output_tokens },
    };
  } finally {
    await rm(workspace, { recursive: true, force: true });
  }
}
