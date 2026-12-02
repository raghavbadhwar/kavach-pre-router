import { date, type Dossier, type Evidence } from "./schema";

export type Check = {
  id: string;
  label: string;
  unit: "rupees" | "ratio" | "basis points" | "text";
  status: "verified" | "exception" | "rejected" | "computed";
  computed?: string;
  claimed?: string;
  note: string;
  citations: Evidence[];
};

const ratio = (a: bigint, b: bigint, scale: bigint) => (a * scale + b / 2n) / b;
const one = /^(CFADS|DEBT_SERVICE|DEBT|EQUITY|GST_TURNOVER|REQUESTED_LOAN)=(\d{1,16})$/;
const bank = /^BANK (\d{4}-(?:0[1-9]|1[0-2]))=(\d{1,16})$/;
const boq = /^BOQ ([A-Z0-9_-]+) (\d{1,12}) x (\d{1,12})$/;
const clause = /^CLAUSE (COVENANT_CAP|CONTINGENCY|TENDER_LIMIT) (\d{4}-\d\d-\d\d)=(\d{1,16})(?: SUPERSEDES ([A-Za-z0-9_-]{1,40}))?(?: VALID_THROUGH (\d{4}-\d\d-\d\d))?$/;
const tenderRule = /^\s*CLAUSE\s+TENDER_LIMIT\b/;
const tenderAmount = /^\s*TENDER_(?:BASE|BID)\b/;
const known = new Set(["DSCR", "DEBT_EQUITY", "GST_VARIANCE", "COVENANT_CAP", "CONTINGENCY", "BOQ_TOTAL", "TENDER_LIMIT", "TENDER_ALLOWED", "TENDER_EXCESS"]);

export function verify(dossier: Dossier): { checks: Check[] } {
  const source = dossier.documents.flatMap(doc => doc.pages.flatMap((lines, page) =>
    lines.map((quote, line) => ({ doc: doc.id, page: page + 1, line: line + 1, quote }))));
  const checks: Check[] = [];
  const grounded = new Map<string, Evidence>();
  for (const { id, source: claim } of dossier.claims) {
    if (source.some(line => line.doc === claim.doc && line.page === claim.page && line.line === claim.line && line.quote === claim.quote)) {
      grounded.set(id, claim);
      if (!known.has(id)) checks.push({ id, label: id, unit: "text", status: "verified", note: "Verbatim source match. Substantive interpretation requires review.", citations: [claim] });
    } else checks.push({ id, label: id, unit: "text", status: "rejected", note: "Claim has no verbatim match at its cited page and line.", citations: [] });
  }

  function measure(id: string, label: string, unit: Check["unit"], computed: bigint, evidence: Evidence[], note: string) {
    const anchor = grounded.get(id);
    const claimed = anchor?.quote.match(/^CLAIM [A-Z_]+=(\d{1,32})$/)?.[1];
    const valid = anchor?.quote.startsWith("CLAIM " + id + "=") && claimed !== undefined;
    checks.push({
      id, label, unit, computed: computed.toString(), claimed: valid ? claimed : undefined,
      status: anchor && !valid ? "rejected" : valid ? (BigInt(claimed!) === computed ? "verified" : "exception") : "computed",
      note: anchor && !valid ? "Cited line does not encode the claimed metric." : note,
      citations: anchor ? [...evidence, anchor] : evidence,
    });
  }
  const reject = (id: string, label: string, note: string, citations: Evidence[]) =>
    checks.push({ id, label, unit: "text", status: "rejected", note, citations });

  function rows(pattern: RegExp) {
    return source.flatMap(line => {
      const match = line.quote.match(pattern);
      return match ? [{ line, match }] : [];
    });
  }
  const facts = rows(one);
  for (const [id, label, numerator, denominator] of [
    ["DSCR", "Debt service coverage", "CFADS", "DEBT_SERVICE"],
    ["DEBT_EQUITY", "Debt to equity", "DEBT", "EQUITY"],
  ] as const) {
    const ns = facts.filter(row => row.match[1] === numerator);
    const ds = facts.filter(row => row.match[1] === denominator);
    const inputs = [...ns, ...ds].map(row => row.line);
    if (ns.length === 1 && ds.length === 1 && BigInt(ds[0].match[2]) > 0n) {
      measure(id, label, "ratio", ratio(BigInt(ns[0].match[2]), BigInt(ds[0].match[2]), 100n), inputs, numerator + " ÷ " + denominator + ".");
    } else if (inputs.length || grounded.has(id)) reject(id, label, "Requires one numerator and one positive denominator.", inputs);
  }

  const cash = rows(bank);
  const gst = facts.filter(row => row.match[1] === "GST_TURNOVER");
  if (cash.length || gst.length || grounded.has("GST_VARIANCE")) {
    const inputs = [...cash, ...gst].map(row => row.line);
    const total = cash.reduce((sum, row) => sum + BigInt(row.match[2]), 0n);
    const months = cash.map(row => row.match[1]).sort().map(month => Number(month.slice(0, 4)) * 12 + Number(month.slice(5)));
    if (months.length === 12 && months.every((month, i) => month === months[0] + i) && gst.length === 1 && total > 0n) {
      const turnover = BigInt(gst[0].match[2]);
      const delta = total > turnover ? total - turnover : turnover - total;
      measure("GST_VARIANCE", "GST vs. bank turnover", "basis points", ratio(delta, total, 10000n), inputs, "Absolute difference ÷ 12-month bank credits.");
    } else reject("GST_VARIANCE", "GST vs. bank turnover", "Requires 12 consecutive months with positive credits and one GST turnover figure.", inputs);
  }

  const clauses = rows(clause);
  const winners = new Map<string, { value: bigint; line: Evidence }>();
  for (const [id, label, unit] of [
    ["COVENANT_CAP", "Effective facility cap", "rupees"],
    ["CONTINGENCY", "Effective contingency rate", "basis points"],
    ["TENDER_LIMIT", "Effective tender limit", "basis points"],
  ] as const) {
    const candidates = clauses.filter(row => row.match[1] === id);
    const ruleLines = id === "TENDER_LIMIT" ? source.filter(line => tenderRule.test(line.quote)) : candidates.map(row => row.line);
    if (!ruleLines.length && !grounded.has(id)) continue;
    const eligible = candidates.filter(row => date.safeParse(row.match[2]).success && row.match[2] <= dossier.asOf)
      .sort((a, b) => b.match[2].localeCompare(a.match[2]));
    const linked = new Set(eligible.map(row => row.line.doc)).size === eligible.length &&
      eligible.every((row, index) => {
        const parent = eligible[index + 1];
        return parent ? row.match[4] === parent.line.doc && row.match[2] > parent.match[2] : !row.match[4];
      });
    if (!eligible.length || !linked || ruleLines.length !== candidates.length ||
      candidates.some(({ match: [, , effective, , , through] }) => !date.safeParse(effective).success ||
        through && (!date.safeParse(through).success || through < effective)) ||
      (eligible[0].match[5] && eligible[0].match[5] < dossier.asOf) ||
      (unit === "basis points" && BigInt(eligible[0].match[3]) > 10000n)) {
      reject(id, label, "No unambiguous chain with an in-force clause at the dossier date.", ruleLines);
      continue;
    }
    const winner = eligible[0];
    const value = BigInt(winner.match[3]);
    winners.set(id, { value, line: winner.line });
    measure(id, label, unit, value, [winner.line, ...eligible.slice(1).map(row => row.line)],
      "Effective " + winner.match[2] + (winner.match[5] ? " through " + winner.match[5] : "") +
      (eligible.length > 1 ? ", supersedes " + eligible.slice(1).map(row => row.match[2]).join(", ") : "") + ".");
  }

  const requested = facts.filter(row => row.match[1] === "REQUESTED_LOAN");
  const cap = winners.get("COVENANT_CAP");
  if (requested.length > 1) reject("FACILITY_LIMIT", "Requested facility vs. cap", "Multiple requested amounts.", requested.map(row => row.line));
  if (cap && requested.length === 1) {
    const excess = BigInt(requested[0].match[2]) - cap.value;
    checks.push({ id: "FACILITY_LIMIT", label: "Requested facility above cap", unit: "rupees", status: excess > 0n ? "exception" : "verified",
      computed: (excess > 0n ? excess : 0n).toString(), note: excess > 0n ? "Requested amount exceeds effective cap." : "Requested amount is within the effective cap.",
      citations: [requested[0].line, cap.line] });
  }

  const items = rows(boq);
  const contingency = winners.get("CONTINGENCY");
  if (items.length || grounded.has("BOQ_TOTAL")) {
    if (items.length && contingency && new Set(items.map(item => item.match[1])).size === items.length) {
      const lines = items.map(({ match, line }) => ({ line, total: BigInt(match[2]) * BigInt(match[3]), id: match[1] }));
      for (const item of lines) measure("BOQ_" + item.id, "BoQ " + item.id, "rupees", item.total, [item.line], "Quantity × unit rate.");
      const subtotal = lines.reduce((sum, item) => sum + item.total, 0n);
      const allowance = ratio(subtotal, 10000n, contingency.value);
      measure("BOQ_TOTAL", "BoQ incl. contingency", "rupees", subtotal + allowance, [...lines.map(item => item.line), contingency.line],
        "Subtotal ₹" + subtotal + " plus ₹" + allowance + " contingency, rounded to the nearest rupee.");
    } else reject("BOQ_TOTAL", "BoQ incl. contingency", "Requires unique BoQ item IDs and a valid effective contingency rate.", items.map(item => item.line));
  }

  const amountLines = source.filter(line => tenderAmount.test(line.quote));
  const tenderRuleLines = source.filter(line => tenderRule.test(line.quote));
  if (amountLines.length || tenderRuleLines.length || grounded.has("TENDER_ALLOWED") || grounded.has("TENDER_EXCESS")) {
    const bases = rows(/^TENDER_BASE=(\d{1,16})$/);
    const bids = rows(/^TENDER_BID=(\d{1,16})$/);
    const limit = winners.get("TENDER_LIMIT");
    if (bases.length === 1 && bids.length === 1 && amountLines.length === 2 && limit && BigInt(bases[0].match[1]) > 0n) {
      const base = BigInt(bases[0].match[1]);
      const bid = BigInt(bids[0].match[1]);
      const allowed = (base * limit.value) / 10000n;
      const excess = bid > allowed ? bid - allowed : 0n;
      const inputs = [bases[0].line, limit.line];
      measure("TENDER_ALLOWED", "Maximum allowed bid", "rupees", allowed, inputs,
        "₹" + base + " × " + limit.value + " basis points ÷ 10,000, rounded down to the highest permitted whole rupee.");
      checks.push({ id: "TENDER_EXCESS", label: "Bid excess above tender limit", unit: "rupees",
        status: excess > 0n ? "exception" : "verified", computed: excess.toString(),
        note: "Bid ₹" + bid + " minus allowed ₹" + allowed + ", with a minimum excess of zero.",
        citations: [bids[0].line, ...inputs] });
    } else {
      reject("TENDER_EXCESS", "Tender limit review required",
        "Requires one positive base, one bid in whole rupees, and an unambiguous in-force limit with source evidence.",
        [...amountLines, ...tenderRuleLines]);
    }
  }
  if (!checks.length) reject("NO_RULE", "Review required", "No supported evidence or rule inputs were supplied.", []);
  return { checks };
}
