import type { Dossier } from "./schema";

const loanDraft = ["CLAIM DSCR=180", "CLAIM DEBT_EQUITY=133", "CLAIM GST_VARIANCE=278", "CLAIM COVENANT_CAP=70000000"];
const tenderDraft = ["CLAIM BOQ_TOTAL=11760000", "CLAIM CONTINGENCY=800"];
export const fixtures: Record<"loan" | "tender", Dossier> = {
  loan: {
    title: "Sharma Steel Pvt. Ltd. · ₹5 Cr SME facility", asOf: "2026-11-23",
    entities: [{ kind: "PERSON", value: "Rajesh Sharma" }, { kind: "COMPANY", value: "Sharma Steel Pvt. Ltd." }],
    documents: [
      { id: "kyc", title: "Borrower KYC", pages: [[
        "Borrower: Sharma Steel Pvt. Ltd.", "Applicant: Rajesh Sharma", "PAN: ABCDE1234F",
        "Aadhaar: 4821-9012-3344", "Bank Account: 00541000276601", "IFSC: HDFC0001403",
        "Email: treasury@example.invalid", "Phone: +91 98765 43210", "REQUESTED_LOAN=50000000",
      ]] },
      { id: "bank", title: "12-month bank cashflows", pages: [[
        ...[8, 9, 8, 9, 9, 10, 8, 9, 9, 10, 9, 10].map((amount, i) => "BANK 2026-" + String(i + 1).padStart(2, "0") + "=" + amount * 1000000),
      ], ["CFADS=18000000", "DEBT_SERVICE=10000000", "DEBT=60000000", "EQUITY=45000000"]] },
      { id: "gst", title: "GST returns", pages: [["GST_TURNOVER=105000000", "Period: 12 months, illustrative underwriting packet."]] },
      { id: "base", title: "2023 Base Loan Agreement", pages: [["CLAUSE COVENANT_CAP 2023-07-01=70000000", "Facility cap applies to the requested tranche."]] },
      { id: "amendment", title: "2026 Amendment Addendum", pages: [["CLAUSE COVENANT_CAP 2026-10-01=45000000 SUPERSEDES base", "This instrument replaces the earlier facility cap."]] },
      { id: "draft", title: "Unverified analyst assertions", pages: [loanDraft] },
    ],
    claims: [
      ...loanDraft.map((quote, i) => ({ id: quote.slice(6).split("=")[0], source: { doc: "draft", page: 1, line: i + 1, quote } })),
      { id: "UNSUPPORTED", source: { doc: "bank", page: 2, line: 1, quote: "No late repayments in the last five years." } },
    ],
  },
  tender: {
    title: "Water infrastructure · Tender audit", asOf: "2026-11-23",
    entities: [{ kind: "COMPANY", value: "Narmada Hydro LLP" }, { kind: "PERSON", value: "Ananya Rao" }, { kind: "MNPI", value: "Project Sandstone" }],
    documents: [
      { id: "bid", title: "Confidential bid cover", pages: [[
        "Bidder: Narmada Hydro LLP", "Bid officer: Ananya Rao", "Confidential project: Project Sandstone",
        "Bank Account: 001409870001623", "IFSC: SBIN0002371", "Email: bidding@example.invalid",
      ]] },
      { id: "boq", title: "Bill of quantities", pages: [[
        "BOQ PUMPS 4 x 1200000", "BOQ PIPING 200 x 21000", "BOQ INSTALL 3 x 333333",
        "BOQ COMMISSION 1 x 1",
      ]] },
      { id: "base", title: "2023 Rate Circular", pages: [["CLAUSE CONTINGENCY 2023-01-01=800", "Earlier contingency rate of eight per cent."]] },
      { id: "amendment", title: "2026 Revised Circular", pages: [["CLAUSE CONTINGENCY 2026-08-01=500 SUPERSEDES base", "Revised contingency rate of five per cent."]] },
      { id: "draft", title: "Unverified estimator assertions", pages: [tenderDraft] },
    ],
    claims: tenderDraft.map((quote, i) => ({ id: quote.slice(6).split("=")[0], source: { doc: "draft", page: 1, line: i + 1, quote } })),
  },
};
