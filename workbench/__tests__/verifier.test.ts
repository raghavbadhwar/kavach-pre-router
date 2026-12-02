import { expect, it } from "vitest";
import { verify } from "../src/lib/kavach/verifier";
import { fixtures } from "../src/lib/kavach/fixtures";
import type { Dossier } from "../src/lib/kavach/schema";
it("recomputes the tender total, catches the +12% trap and selects the effective amendment", () => {
  const report = verify(fixtures.tender);
  expect(report.checks.find(item => item.id === "BOQ_TOTAL")).toMatchObject({ computed: "10500000", claimed: "11760000", status: "exception" });
  expect(report.checks.find(item => item.id === "CONTINGENCY")).toMatchObject({ computed: "500", claimed: "800", status: "exception" });
});
it("rejects claims that lack an exact verbatim page and line match", () => {
  const report = verify(fixtures.loan);
  expect(report.checks.find(item => item.id === "UNSUPPORTED")).toMatchObject({ status: "rejected" });
  expect(report.checks.find(item => item.id === "DSCR")?.computed).toBe("180");
});

it("rejects an unrelated newer clause and ignores a future explicitly linked amendment", () => {
  const loan = structuredClone(fixtures.loan);
  loan.documents.push({ id: "unrelated", title: "Unrelated contract", pages: [["CLAUSE COVENANT_CAP 2026-11-05=1"]] });
  expect(verify(loan).checks.find(item => item.id === "COVENANT_CAP")).toMatchObject({ status: "rejected" });
  loan.documents[loan.documents.length - 1].pages = [["CLAUSE COVENANT_CAP 2027-01-01=1 SUPERSEDES amendment"]];
  expect(verify(loan).checks.find(item => item.id === "COVENANT_CAP")).toMatchObject({ computed: "45000000", status: "exception" });
});

function tenderInput(bid = "1120000000"): Dossier {
  return {
    title: "File #8,412",
    asOf: "2026-11-23",
    entities: [],
    documents: [
      { id: "estimate", title: "Cost estimate", pages: [["TENDER_BASE=1000000000"]] },
      { id: "bid", title: "Bid offer", pages: [[`TENDER_BID=${bid}`]] },
      { id: "earlier", title: "Earlier circular", pages: [["CLAUSE TENDER_LIMIT 2025-01-01=9500 VALID_THROUGH 2026-07-31"]] },
      { id: "current", title: "Updated circular", pages: [["CLAUSE TENDER_LIMIT 2026-08-01=9420 SUPERSEDES earlier VALID_THROUGH 2026-12-31"]] },
    ],
    claims: [],
  };
}

it("calculates File #8,412 in integer rupees from the in-force circular and cites source lines", () => {
  const checks = verify(tenderInput()).checks;
  expect(checks.find(check => check.id === "TENDER_LIMIT")).toMatchObject({
    computed: "9420", unit: "basis points", citations: [{ doc: "current", page: 1, line: 1 }, { doc: "earlier", page: 1, line: 1 }],
  });
  expect(checks.find(check => check.id === "TENDER_ALLOWED")).toMatchObject({ computed: "942000000", unit: "rupees" });
  expect(checks.find(check => check.id === "TENDER_EXCESS")).toMatchObject({
    computed: "178000000", unit: "rupees", status: "exception",
    citations: [{ doc: "bid", page: 1, line: 1 }, { doc: "estimate", page: 1, line: 1 }, { doc: "current", page: 1, line: 1 }],
  });
});

it("records a one-rupee excess and rejects a fractional rupee at intake to the verifier", () => {
  expect(verify(tenderInput("942000001")).checks.find(check => check.id === "TENDER_EXCESS")).toMatchObject({
    computed: "1", unit: "rupees", status: "exception",
  });
  const invalid = verify(tenderInput("942000000.01"));
  expect(invalid.checks.find(check => check.id === "TENDER_EXCESS")).toMatchObject({ status: "rejected" });
});

it("floors a fractional cap to the highest lawful whole-rupee bid", () => {
  const input = tenderInput("942000001");
  input.documents[0].pages[0][0] = "TENDER_BASE=1000000001";
  const checks = verify(input).checks;
  expect(checks.find(check => check.id === "TENDER_ALLOWED")).toMatchObject({ computed: "942000000" });
  expect(checks.find(check => check.id === "TENDER_EXCESS")).toMatchObject({ computed: "1", status: "exception" });
});

it.each([
  ["superseded circular missing", (input: Dossier) => { input.documents.splice(2, 1); }],
  ["in-force circular expired", (input: Dossier) => { input.asOf = "2027-01-01"; }],
  ["competing effective rules", (input: Dossier) => {
    input.documents.push({ id: "unlinked", title: "Competing circular", pages: [["CLAUSE TENDER_LIMIT 2026-09-01=9200"]] });
  }],
  ["malformed amendment", (input: Dossier) => {
    input.documents.push({ id: "unparsed", title: "Broken circular", pages: [["CLAUSE TENDER_LIMIT invalid=9200"]] });
  }],
  ["cost source missing", (input: Dossier) => { input.documents.shift(); }],
] as const)("routes File #8,412 to review when %s", (_case, alter) => {
  const input = tenderInput();
  alter(input);
  expect(verify(input).checks.find(check => check.id === "TENDER_EXCESS")).toMatchObject({ status: "rejected" });
});
