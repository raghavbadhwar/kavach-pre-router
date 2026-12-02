/** A Node 24 client for the local OpenAI-compatible chat endpoint. */
import { closeSync, constants, fstatSync, openSync, readSync } from "node:fs";
import { Agent, request } from "node:http";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const maxToken = 4_096;
const maxBody = 2_000_000;
const fixture = "Contact: node.contact@example.invalid. Archive the receipt in 17 days.";

class GatewayClientError extends Error {}

function gatewayUrl(baseUrl) {
  try {
    const base = new URL(baseUrl);
    if (base.protocol !== "http:" || !["127.0.0.1", "[::1]"].includes(base.hostname)
        || base.username || base.password || baseUrl.includes("?") || baseUrl.includes("#")
        || !["/", "/v1", "/v1/"].includes(base.pathname) || base.port === "0") {
      throw new Error();
    }
    return new URL("/v1/chat/completions", base);
  } catch {
    throw new GatewayClientError("Use a loopback HTTP gateway base URL.");
  }
}

function tokenFrom(path) {
  try {
    const file = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
    try {
      const info = fstatSync(file);
      if (!info.isFile() || (info.mode & 0o077) || info.size < 1 || info.size > maxToken) throw new Error();
      const bytes = Buffer.alloc(maxToken + 1);
      let size = 0;
      while (size < bytes.length) {
        const length = readSync(file, bytes, size, bytes.length - size, null);
        if (!length) break;
        size += length;
      }
      const token = bytes.subarray(0, size).toString("utf8").trim();
      if (size > maxToken || !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token)) throw new Error();
      return token;
    } finally {
      closeSync(file);
    }
  } catch {
    throw new GatewayClientError("Use a private file containing a Kavach bearer credential.");
  }
}

/**
 * Create a local client. Call complete({model, messages}) for a JSON reply and close() when finished.
 * The request has one destination and never follows redirects or uses the global Agent.
 */
export function createGatewayClient({ baseUrl, tokenFile }) {
  const endpoint = gatewayUrl(baseUrl);
  const agent = new Agent({ keepAlive: true, proxyEnv: {} });
  return {
    async complete(payload) {
      if (payload?.stream === true) throw new GatewayClientError("The local client expects a JSON chat reply.");
      const body = Buffer.from(JSON.stringify(payload));
      if (body.length > maxBody) throw new GatewayClientError("Chat request exceeds the local body limit.");
      const token = tokenFrom(tokenFile);
      return new Promise((resolve, reject) => {
        const call = request(endpoint, {
          agent, method: "POST", signal: AbortSignal.timeout(15_000),
          headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", "Content-Length": body.length },
        }, (reply) => {
          reply.on("error", () => reject(new GatewayClientError("Gateway response was interrupted.")));
          if (reply.statusCode !== 200) {
            reply.destroy();
            reject(new GatewayClientError(`Gateway returned HTTP ${reply.statusCode}.`));
            return;
          }
          const chunks = [];
          let received = 0;
          reply.on("data", (chunk) => {
            received += chunk.length;
            if (received > maxBody) {
              reply.destroy();
              reject(new GatewayClientError("Gateway response exceeds the local body limit."));
            } else {
              chunks.push(chunk);
            }
          });
          reply.on("end", () => {
            try {
              resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")));
            } catch {
              reject(new GatewayClientError("Gateway returned invalid JSON."));
            }
          });
        });
        call.on("error", () => reject(new GatewayClientError("Loopback gateway request failed.")));
        call.end(body);
      });
    },
    close() { agent.destroy(); },
  };
}

async function main() {
  const { values } = parseArgs({
    options: { base: { type: "string" }, "token-file": { type: "string" }, model: { type: "string", default: "kavach-echo" } },
  });
  const client = createGatewayClient({ baseUrl: values.base, tokenFile: values["token-file"] });
  try {
    const reply = await client.complete({ model: values.model, messages: [{ role: "user", content: fixture }] });
    if (reply?.choices?.[0]?.message?.content !== fixture) {
      throw new GatewayClientError("Synthetic round trip changed the protected value or the required fact.");
    }
    process.stdout.write('{"synthetic_fixture":"node-contact","exact_authorized_echo":true}\n');
  } finally {
    client.close();
  }
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  main().catch((error) => {
    console.error(error instanceof GatewayClientError ? error.message : "Use --base and --token-file to run the synthetic chat smoke.");
    process.exitCode = 1;
  });
}
