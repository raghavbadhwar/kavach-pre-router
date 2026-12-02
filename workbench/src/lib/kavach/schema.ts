import { z } from "zod";

export const residency = z.enum(["ONPREM_ONLY", "CLOUD_ALLOWED"]);
export type Residency = z.infer<typeof residency>;
export const date = z.iso.date();
const id = z.string().regex(/^[A-Za-z0-9_-]{1,40}$/);
const text = z.string().min(1).max(500).regex(/^[^\r\n]+$/);
export const evidence = z.object({
  doc: id, page: z.number().int().min(1).max(60), line: z.number().int().min(1).max(120), quote: text,
}).strict();
export const dossier = z.object({
  title: text,
  asOf: date,
  entities: z.array(z.object({ kind: z.enum(["PERSON", "COMPANY", "MNPI"]), value: text.min(3) }).strict()).max(50).default([]),
  documents: z.array(z.object({ id, title: text, pages: z.array(z.array(text).max(120)).min(1).max(60) }).strict()).min(1).max(25),
  claims: z.array(z.object({ id, source: evidence }).strict()).max(100).default([]),
}).strict().superRefine((value, ctx) => {
  for (const key of ["documents", "claims"] as const) {
    const ids = value[key].map(item => item.id);
    if (new Set(ids).size !== ids.length) ctx.addIssue({ code: "custom", path: [key], message: "IDs must be unique." });
  }
});
export type Dossier = z.infer<typeof dossier>;
export type Evidence = z.infer<typeof evidence>;
export const scopes = ["loan", "tender", "tender-8412", "custom"] as const;
export const runRequest = z.object({
  scenario: z.enum(scopes), mode: residency.default("ONPREM_ONLY"), custom: z.string().max(200_000).optional(),
}).strict();
