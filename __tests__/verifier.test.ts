import { expect, it } from "vitest";
import { verify } from "../src/lib/kavach/verifier";
import { fixtures } from "../src/lib/kavach/fixtures";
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
