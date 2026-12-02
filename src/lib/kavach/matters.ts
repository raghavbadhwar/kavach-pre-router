import { createCipheriv, createDecipheriv, createHmac, randomBytes } from "node:crypto";
import { closeSync, constants, fstatSync, lstatSync, openSync, readFileSync } from "node:fs";
import { isAbsolute, join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { AuditRecord } from "./audit";
import type { Approval, Certificate } from "./pipeline";

type Actor = Pick<Approval, "identity" | "role">;
type MatterRecord = {
  record: AuditRecord;
  approvals: Approval[];
  certificate?: Certificate;
  assigned?: { analyst: string; manager: string };
};
export type Matter = MatterRecord & { session: string; expires: number };
type Mutation<T> = (matter: MatterRecord) => { response: T; changed?: boolean };
type Store = {
  sessionKey: Buffer;
  count(now: number): number;
  add(id: string, matter: Matter, now: number): boolean;
  update<T>(id: string, session: string, now: number, mutate: Mutation<T>, actor?: Actor): T | null;
  queue(now: number, actor: Actor): Array<{ id: string; expires: number; state: string }>;
};

function assignedTo(matter: MatterRecord, actor?: Actor) {
  return actor !== undefined && matter.assigned?.[actor.role] === actor.identity;
}

const limit = 40;
const active = new Map<string, Matter>();
const memory: Store = {
  sessionKey: randomBytes(32),
  count(now) {
    for (const [id, matter] of active) if (matter.expires <= now) active.delete(id);
    return active.size;
  },
  add(id, matter, now) {
    if (this.count(now) >= limit) return false;
    active.set(id, matter);
    setTimeout(() => active.delete(id), matter.expires - now).unref();
    return true;
  },
  update(id, session, now, mutate) {
    const matter = active.get(id);
    return matter && matter.session === session && matter.expires > now ? mutate(matter).response : null;
  },
  queue() { return []; },
};

function readKey(path: string) {
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.mode & 0o077 || stat.size > 66) throw new Error("Invalid state key file.");
    const key = readFileSync(fd, "ascii").trim();
    if (!/^[0-9a-f]{64}$/i.test(key)) throw new Error("Invalid state key.");
    return Buffer.from(key, "hex");
  } finally {
    closeSync(fd);
  }
}

function persistentStore(directory: string, keyPath: string): Store {
  const stat = lstatSync(directory);
  if (!isAbsolute(directory) || !stat.isDirectory() || stat.mode & 0o077)
    throw new Error("Expected a private state directory.");
  const master = readKey(keyPath);
  const derive = (purpose: string) => createHmac("sha256", master).update("kavach/workbench/v1/" + purpose).digest();
  const encryptionKey = derive("records");
  const ownerKey = derive("owner");
  const path = join(directory, "matters.sqlite");
  try {
    closeSync(openSync(path, "wx", 0o600));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
  }
  const database = lstatSync(path);
  if (!database.isFile() || database.mode & 0o077) throw new Error("Expected a private state database.");
  const db = new DatabaseSync(path);
  db.exec("PRAGMA busy_timeout=2000; PRAGMA secure_delete=ON");
  db.exec(`CREATE TABLE IF NOT EXISTS workbench_metadata (id INTEGER PRIMARY KEY CHECK (id = 1), verifier TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS workbench_matters (
      id TEXT PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL, ciphertext BLOB NOT NULL
    );
    CREATE INDEX IF NOT EXISTS workbench_expiry ON workbench_matters(expires)`);
  const verifier = derive("key verifier").toString("hex");
  db.prepare("INSERT OR IGNORE INTO workbench_metadata VALUES (1, ?)").run(verifier);
  if (db.prepare("SELECT verifier FROM workbench_metadata WHERE id = 1").get()?.verifier !== verifier) {
    db.close();
    throw new Error("Workbench state key changed.");
  }
  const lookupOwner = (session: string) => createHmac("sha256", ownerKey).update(session).digest("hex");
  const aad = (id: string, owner: string, expiry: number) => Buffer.from(JSON.stringify([id, owner, expiry]));
  function seal(id: string, owner: string, expiry: number, record: MatterRecord) {
    const iv = randomBytes(12);
    const cipher = createCipheriv("aes-256-gcm", encryptionKey, iv);
    cipher.setAAD(aad(id, owner, expiry));
    const payload = Buffer.concat([cipher.update(JSON.stringify(record), "utf8"), cipher.final()]);
    return Buffer.concat([iv, cipher.getAuthTag(), payload]);
  }
  function transaction<T>(fn: () => T): T {
    db.exec("BEGIN IMMEDIATE");
    try {
      const result = fn();
      db.exec("COMMIT");
      return result;
    } catch (error) {
      db.exec("ROLLBACK");
      throw error;
    }
  }
  const prune = db.prepare("DELETE FROM workbench_matters WHERE expires <= ?");
  const count = db.prepare("SELECT count(*) AS active FROM workbench_matters WHERE expires > ?");
  const insert = db.prepare("INSERT INTO workbench_matters VALUES (?, ?, ?, ?)");
  const read = db.prepare("SELECT owner, expires, ciphertext FROM workbench_matters WHERE id = ? AND expires > ?");
  const activeRows = db.prepare("SELECT id, owner, expires, ciphertext FROM workbench_matters WHERE expires > ? ORDER BY expires DESC");
  const update = db.prepare("UPDATE workbench_matters SET ciphertext = ? WHERE id = ? AND owner = ?");
  function openRecord(id: string, row: Record<string, unknown>) {
    const owner = row.owner as string;
    const expires = row.expires as number;
    const bytes = Buffer.from(row.ciphertext as Uint8Array);
    const decipher = createDecipheriv("aes-256-gcm", encryptionKey, bytes.subarray(0, 12));
    decipher.setAuthTag(bytes.subarray(12, 28));
    decipher.setAAD(aad(id, owner, expires));
    const record: MatterRecord = JSON.parse(Buffer.concat([decipher.update(bytes.subarray(28)), decipher.final()]).toString());
    return { owner, expires, record };
  }
  return {
    sessionKey: derive("browser session"),
    count(now) {
      return count.get(now)!.active as number;
    },
    add(id, { session, expires, ...record }, now) {
      return transaction(() => {
        prune.run(now);
        if (this.count(now) >= limit) return false;
        const owner = lookupOwner(session);
        insert.run(id, owner, expires, seal(id, owner, expires, record));
        return true;
      });
    },
    update(id, session, now, mutate, actor) {
      return transaction(() => {
        prune.run(now);
        const row = read.get(id, now);
        if (!row || !actor && row.owner !== lookupOwner(session)) return null;
        const { record, owner, expires } = openRecord(id, row);
        if (record.assigned ? !assignedTo(record, actor) : owner !== lookupOwner(session)) return null;
        const { response, changed } = mutate(record);
        if (changed) update.run(seal(id, owner, expires, record), id, owner);
        return response;
      });
    },
    queue(now, actor) {
      return activeRows.all(now).flatMap(row => {
        const id = row.id as string;
        const { record, expires } = openRecord(id, row);
        if (!assignedTo(record, actor)) return [];
        const state = record.certificate ? "released" : record.approvals.length ? "awaiting-manager" : "awaiting-analyst";
        return [{ id, expires, state }];
      });
    },
  };
}

let isolated: Store | undefined;
export function matterStore(airGapped: boolean): Store {
  if (!airGapped) return memory;
  const directory = process.env.KAVACH_WORKBENCH_STATE_DIR;
  const keyPath = process.env.KAVACH_WORKBENCH_STATE_KEY_FILE;
  if (!directory || !keyPath) throw new Error("Offline workbench state is unconfigured.");
  return isolated ??= persistentStore(directory, keyPath);
}
