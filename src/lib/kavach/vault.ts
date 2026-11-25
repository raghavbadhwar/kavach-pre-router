import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import nlp from "compromise";
import type { Dossier } from "./schema";

export type Scope = { tenantId: string; matterId: string; sessionId: string; ttlSeconds: number };
type Entity = Dossier["entities"][number];
const token = /\[[A-Z]+_[1-9]\d*\]/g;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
type Span = { start: number; end: number; kind: string };

function luhn(value: string) {
  const digits = value.replace(/\D/g, "");
  if (digits.length < 13 || digits.length > 19 || /^([0-9])\1+$/.test(digits)) return false;
  return [...digits].reduce((sum, digit, index) => {
    const n = Number(digit) * ((digits.length - index) % 2 === 0 ? 2 : 1);
    return sum + (n > 9 ? n - 9 : n);
  }, 0) % 10 === 0;
}

export function createVault(scope: Scope, createdAt = Date.now(), entities: Entity[] = []) {
  const owner = { ...scope };
  const key = randomBytes(32);
  const encrypted = new Map<string, Buffer>();
  const counters = new Map<string, number>();

  function read(entry: Buffer) {
    const decipher = createDecipheriv("aes-256-gcm", key, entry.subarray(0, 12));
    decipher.setAuthTag(entry.subarray(12, 28));
    return Buffer.concat([decipher.update(entry.subarray(28)), decipher.final()]).toString("utf8");
  }

  function replace(kind: string, value: string) {
    for (const [placeholder, entry] of encrypted) {
      if (placeholder.startsWith("[" + kind + "_") && read(entry) === value) return placeholder;
    }
    const count = (counters.get(kind) ?? 0) + 1;
    counters.set(kind, count);
    const placeholder = "[" + kind + "_" + count + "]";
    const iv = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", key, iv);
    const ciphertext = Buffer.concat([cipher.update(value, "utf8"), cipher.final()]);
    encrypted.set(placeholder, Buffer.concat([iv, cipher.getAuthTag(), ciphertext]));
    return placeholder;
  }

  function mask(input: string, hide?: (value: string, replacement: string) => void) {
    if (input.match(token)) throw new Error("Source text contains a reserved vault placeholder.");
    // Match whole lines so classifier-generated names can never consume a page boundary.
    return input.split("\n").map(line => {
      const spans: Span[] = [];
      const add = (kind: string, pattern: RegExp, valid = (_: string) => true) => {
        for (const match of line.matchAll(pattern)) {
          const value = match[1] ?? match[0];
          const start = match.index + (match[1] ? match[0].length - value.length : 0);
          const end = start + value.length;
          if (valid(value) && !spans.some(span => start < span.end && end > span.start)) {
            spans.push({ start, end, kind });
          }
        }
      };
      for (const entity of [...entities].sort((a, b) => b.value.length - a.value.length)) {
        add(entity.kind, new RegExp("(?<![\\p{L}\\p{N}])" + escape(entity.value) + "(?![\\p{L}\\p{N}])", "giu"));
      }
      add("EMAIL", /\b[\w.%+-]+@[\w.-]+\.[a-z]{2,}\b/gi);
      add("PAN", /\b[A-Z]{5}[0-9]{4}[A-Z]\b/gi);
      add("IFSC", /\b[A-Z]{4}0[A-Z0-9]{6}\b/gi);
      add("ACCOUNT", /\b(?:bank\s+account(?:\s+(?:no\.?|number))?|account\s+(?:no\.?|number)|a\/c)\s*[:#=]?\s*([0-9]{8,18})\b/gi);
      add("AADHAAR", /\b(?:aadhaar|uidai)\s*[:#=]?\s*(\d{4}[ -]?\d{4}[ -]?\d{4})\b/gi);
      add("CARD", /(?<![\d -]\d)\b(?:\d[ -]?){12,18}\d\b(?![ -]?\d)/g, luhn);
      add("AADHAAR", /(?<!\d[ -])\b(?:[2-9]\d{11}|[2-9]\d{3}(?:-\d{4}){2}|[2-9]\d{3}(?: \d{4}){2})\b(?![ -]?\d)/g);
      add("PHONE", /(?<!\d)(?:\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)/g);
      add("COMPANY", /\b[\p{Lu}][\p{L}&'-]*(?: +[\p{Lu}][\p{L}&'-]*){0,6} +(?:Pvt\.? +Ltd\.?|Private Limited|Limited|LLP)(?![\p{L}])/gu);
      add("PERSON", /\b(?:contact|applicant|customer|signatory|bid officer|director|name):\s*([\p{Lu}][\p{L}'’-]+(?:\s+[\p{Lu}][\p{L}'’-]+){1,4})/gu);
      const words = nlp(line);
      for (const [kind, names] of [["PERSON", words.people().out("array")], ["COMPANY", words.organizations().out("array")]] as const) {
        for (const name of names as string[]) {
          if (name.trim().includes(" ")) add(kind, new RegExp("(?<![\\p{L}])" + escape(name.trim()) + "(?![\\p{L}])", "gu"));
        }
      }
      let offset = 0;
      let output = "";
      for (const { start, end, kind } of spans.sort((a, b) => a.start - b.start)) {
        const value = line.slice(start, end);
        const replacement = replace(kind, value);
        hide?.(value, replacement);
        output += line.slice(offset, start) + replacement;
        offset = end;
      }
      return output + line.slice(offset);
    }).join("\n");
  }

  return {
    mask,
    get count() { return encrypted.size; },
    resolve(requester: Scope, text: string, now = Date.now()) {
      if (now >= createdAt + owner.ttlSeconds * 1000 ||
        owner.tenantId !== requester.tenantId || owner.matterId !== requester.matterId ||
        owner.sessionId !== requester.sessionId || owner.ttlSeconds !== requester.ttlSeconds) {
        throw new Error("Vault scope rejected or expired.");
      }
      return text.replace(token, placeholder => {
        const entry = encrypted.get(placeholder);
        if (!entry) throw new Error("Unknown vault token.");
        return read(entry);
      });
    },
  };
}
