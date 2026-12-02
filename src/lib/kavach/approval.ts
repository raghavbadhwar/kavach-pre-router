import { createHash, timingSafeEqual } from "node:crypto";
import { closeSync, constants, fstatSync, openSync, readSync } from "node:fs";
import { isAbsolute } from "node:path";
import { z } from "zod";
import type { Approval } from "./pipeline";

const hexKey = /^[0-9a-f]{64}$/;
const roster = z.array(z.object({
  identity: z.string().regex(/^[a-z0-9][a-z0-9._-]{0,63}$/),
  role: z.enum(["analyst", "manager"]),
  sha256: z.string().regex(hexKey),
}).strict()).min(2).max(128);

const digest = (key: string) => createHash("sha256").update(key).digest();

function readRoster(path: string) {
  if (!isAbsolute(path)) throw new Error("Expected an absolute approval roster path.");
  const file = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(file);
    const buffer = Buffer.alloc(32_769);
    if (!stat.isFile() || stat.mode & 0o077 || stat.size < 2 || stat.size >= buffer.length)
      throw new Error("Expected a private approval roster.");
    let size = 0;
    while (size < buffer.length) {
      const length = readSync(file, buffer, size, buffer.length - size, null);
      if (length === 0) break;
      size += length;
    }
    if (size !== stat.size) throw new Error("Replace approval rosters atomically.");
    const entries = roster.parse(JSON.parse(buffer.subarray(0, size).toString("utf8")));
    if (new Set(entries.map(entry => entry.identity)).size !== entries.length ||
      new Set(entries.map(entry => entry.sha256)).size !== entries.length ||
      new Set(entries.map(entry => entry.role)).size !== 2) throw new Error("Invalid approval roster.");
    return entries;
  } finally {
    closeSync(file);
  }
}

export function approvalCredentials(isolated: boolean) {
  const path = process.env.KAVACH_WORKBENCH_APPROVERS_FILE;
  const analyst = process.env.KAVACH_ANALYST_KEY;
  const manager = process.env.KAVACH_MANAGER_KEY;
  if (path !== undefined) {
    if (analyst !== undefined || manager !== undefined) throw new Error("Configure one approval method.");
    const entries = readRoster(path);
    return {
      demo: false,
      identify(role: Approval["role"], key: string) {
        if (!hexKey.test(key)) return undefined;
        const provided = digest(key);
        let identity: string | undefined;
        for (const entry of entries) {
          if (timingSafeEqual(Buffer.from(entry.sha256, "hex"), provided) && entry.role === role)
            identity = entry.identity;
        }
        return identity;
      },
    };
  }
  const configured = Boolean(analyst && manager && analyst !== manager);
  if ((!configured && (isolated || analyst !== undefined || manager !== undefined)) ||
    (isolated && [analyst, manager].some(key => key === "analyst-demo" || key === "manager-demo")))
    throw new Error("Configure two distinct private approval keys.");
  return {
    demo: !configured,
    identify(role: Approval["role"], key: string) {
      const expected = configured ? (role === "analyst" ? analyst! : manager!) : role + "-demo";
      return timingSafeEqual(digest(expected), digest(key)) ? (configured ? "local-" : "demo-") + role : undefined;
    },
  };
}
