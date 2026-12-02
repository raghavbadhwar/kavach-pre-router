import { createHash, createPublicKey, timingSafeEqual, verify } from "node:crypto";
import { closeSync, constants, fstatSync, openSync, readSync } from "node:fs";
import { isAbsolute } from "node:path";
import { z } from "zod";
import type { Approval } from "./pipeline";

const hexKey = /^[0-9a-f]{64}$/;
export const approvalIdentity = z.string().regex(/^[a-z0-9][a-z0-9._-]{0,63}$/);
const roster = z.array(z.object({
  identity: approvalIdentity,
  role: z.enum(["analyst", "manager"]),
  sha256: z.string().regex(hexKey),
}).strict()).min(2).max(128);

const digest = (key: string) => createHash("sha256").update(key).digest();

function readPrivateJson(path: string) {
  if (!isAbsolute(path)) throw new Error("Expected an absolute configuration path.");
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
    return JSON.parse(buffer.subarray(0, size).toString("utf8")) as unknown;
  } finally {
    closeSync(file);
  }
}

function readRoster(path: string) {
  const entries = roster.parse(readPrivateJson(path));
  if (new Set(entries.map(entry => entry.identity)).size !== entries.length ||
    new Set(entries.map(entry => entry.sha256)).size !== entries.length ||
    new Set(entries.map(entry => entry.role)).size !== 2) throw new Error("Invalid approval roster.");
  return entries;
}

const identitySource = z.object({ issuer: z.string().min(1).max(200), publicKeyPem: z.string().max(512) }).strict();
const assertionHeader = z.object({ alg: z.literal("EdDSA"), typ: z.literal("JWT") }).strict();
const assertionClaims = z.object({
  iss: z.string(), aud: z.literal("kavach-workbench"), sub: approvalIdentity,
  iat: z.int(), exp: z.int(), nbf: z.int().optional(),
}).strict();

function localIdentity(path: string) {
  const source = identitySource.parse(readPrivateJson(path));
  const key = createPublicKey(source.publicKeyPem);
  if (key.asymmetricKeyType !== "ed25519") throw new Error("Expected a local Ed25519 issuer.");
  function decoded(input: string) {
    const bytes = Buffer.from(input, "base64url");
    if (bytes.toString("base64url") !== input) throw new Error("Invalid local assertion.");
    return bytes;
  }
  return (token: string) => {
    const parts = token.match(/^([A-Za-z0-9_-]{1,128})\.([A-Za-z0-9_-]{1,1024})\.([A-Za-z0-9_-]{86})$/);
    if (!parts) return undefined;
    const [, head, body, signature] = parts;
    try {
      if (!verify(null, Buffer.from(head + "." + body), key, decoded(signature))) return undefined;
      assertionHeader.parse(JSON.parse(decoded(head).toString("utf8")));
      const claims = assertionClaims.parse(JSON.parse(decoded(body).toString("utf8")));
      const now = Math.floor(Date.now() / 1000);
      if (claims.iss !== source.issuer || claims.iat > now || claims.exp <= now || claims.exp - claims.iat > 300 ||
        (claims.nbf !== undefined && claims.nbf > now)) return undefined;
      return claims.sub;
    } catch { return undefined; }
  };
}

export function approvalCredentials(isolated: boolean) {
  const path = process.env.KAVACH_WORKBENCH_APPROVERS_FILE;
  const identityPath = process.env.KAVACH_WORKBENCH_IDENTITY_FILE;
  const analyst = process.env.KAVACH_ANALYST_KEY;
  const manager = process.env.KAVACH_MANAGER_KEY;
  if (path !== undefined) {
    if (analyst !== undefined || manager !== undefined) throw new Error("Configure one approval method.");
    const entries = readRoster(path);
    const identifyAssertion = identityPath === undefined ? undefined : localIdentity(identityPath);
    return {
      demo: false,
      named: true,
      known(role: Approval["role"], identity: string) {
        return entries.some(entry => entry.identity === identity && entry.role === role);
      },
      identify(role: Approval["role"], key: string) {
        if (identifyAssertion) {
          const identity = identifyAssertion(key);
          return entries.find(entry => entry.identity === identity && entry.role === role)?.identity;
        }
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
  if (identityPath !== undefined) throw new Error("Configure a named approval roster for the configured issuer.");
  const configured = Boolean(analyst && manager && analyst !== manager);
  if ((!configured && (isolated || analyst !== undefined || manager !== undefined)) ||
    (isolated && [analyst, manager].some(key => key === "analyst-demo" || key === "manager-demo")))
    throw new Error("Configure two distinct private approval keys.");
  return {
    demo: !configured,
    named: false,
    known: () => false,
    identify(role: Approval["role"], key: string) {
      const expected = configured ? (role === "analyst" ? analyst! : manager!) : role + "-demo";
      return timingSafeEqual(digest(expected), digest(key)) ? (configured ? "local-" : "demo-") + role : undefined;
    },
  };
}
