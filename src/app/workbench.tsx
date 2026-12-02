"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowDownToLine, ArrowLeft, ArrowRight, CheckCircle2, ChevronDown, LoaderCircle, Printer, ShieldCheck, TriangleAlert } from "lucide-react";
import { Button } from "./components/button";
import { AssignedReview } from "./components/assigned-review";
import { Task, TaskContent, TaskTrigger } from "./components/task";
import type { Approval, Certificate, RunResult } from "../lib/kavach/pipeline";
import type { Evidence, Residency } from "../lib/kavach/schema";
import type { Check } from "../lib/kavach/verifier";

type Result = RunResult & { provisionalHash: string; demoApproval: boolean; namedReview: boolean };
type Scenario = "loan" | "tender" | "tender-8412" | "custom";
type CompletedRun = { scenario: Scenario; mode: Residency; input: string; result: Result };
const isFinding = (check: Check) => check.status === "exception" || check.status === "rejected";
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const cost = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });
const stages = ["Intake", "Privacy vault", "Model router", "Verification", "Decision & certificate"];
const label = (status: string) => status.charAt(0).toUpperCase() + status.slice(1);
function format(value: string | undefined, unit: Check["unit"]) {
  if (value === undefined) return "—";
  if (unit === "rupees") return money.format(BigInt(value));
  if (unit === "ratio" || unit === "basis points") {
    const n = BigInt(value);
    return (n / 100n).toString() + "." + String(n % 100n).padStart(2, "0") + (unit === "ratio" ? "×" : "%");
  }
  return value;
}
function rawHighlight(line: Result["raw"][number]["pages"][number][number]) {
  const fragments: ReactNode[] = [];
  let offset = 0;
  for (const { value, token } of line.parts) {
    const index = line.quote.indexOf(value, offset);
    if (index < 0) continue;
    fragments.push(line.quote.slice(offset, index), <mark key={index} title={token}>{value}</mark>);
    offset = index + value.length;
  }
  return <>{fragments}{line.quote.slice(offset)}</>;
}
function Bars({ local }: { local: number }) {
  return <div className="route-bar" aria-label={local + "% local model routes"}><span style={{ width: local + "%" }} /></div>;
}
function Stat({ title, value, hint, alert }: { title: string; value: string; hint: string; alert?: boolean }) {
  return <div className="stat"><span className="caps">{title}</span><div><strong className={alert ? "alert-text" : ""}>{value}</strong><small>{hint}</small></div></div>;
}
function ChoiceBar({ label, name, value, choices, onChange }: {
  label: string; name: string; value: string;
  choices: { value: string; label: string; disabled?: boolean }[];
  onChange: (value: string) => void;
}) {
  return <fieldset className="choice-bar" role="radiogroup" aria-label={label}>
    {choices.map(choice => <label key={choice.value}>
      <input className="sr-only" type="radio" name={name} value={choice.value}
        checked={value === choice.value} disabled={choice.disabled} onChange={() => onChange(choice.value)} />
      {choice.label}
    </label>)}
  </fieldset>;
}
async function send(payload: unknown) {
  const response = await fetch("/api/verify-dossier", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), cache: "no-store",
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Request failed.");
  return data;
}

export default function Workbench() {
  const [scenario, setScenario] = useState<Scenario>("loan");
  const [mode, setMode] = useState<Residency>("ONPREM_ONLY");
  const [comparison, setComparison] = useState(false);
  const [custom, setCustom] = useState("");
  const [completed, setCompleted] = useState<CompletedRun>();
  const [showAll, setShowAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [docId, setDocId] = useState("");
  const [page, setPage] = useState(1);
  const [selectedLine, setSelectedLine] = useState<number>();
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [certificate, setCertificate] = useState<Certificate>();
  const [key, setKey] = useState("");
  const [approving, setApproving] = useState(false);
  const started = useRef(false);
  const lineRef = useRef<HTMLDivElement | null>(null);
  const citationRef = useRef<HTMLButtonElement | null>(null);

  const result = !busy && completed?.scenario === scenario && completed.mode === mode &&
    (scenario !== "custom" || completed.input === custom) ? completed.result : undefined;

  function clearCitation() {
    citationRef.current = null;
    setSelectedLine(undefined);
  }

  async function run(nextScenario: Scenario, nextMode: Residency, input = "", assignment?: { key: string; manager: string }) {
    setCompleted(undefined); setCertificate(undefined); setApprovals([]); setError(""); setKey(""); setBusy(true);
    setShowAll(false); clearCitation();
    try {
      const response: Result = await send({ scenario: nextScenario, mode: nextMode, custom: input, assignment });
      setCompleted({ scenario: nextScenario, mode: nextMode, input, result: response });
      setDocId(response.raw[0].id); setPage(1);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to verify dossier."); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    if (!started.current) { started.current = true; void run("loan", "ONPREM_ONLY"); }
  }, []);

  useEffect(() => {
    if (selectedLine !== undefined) {
      lineRef.current?.focus({ preventScroll: true });
      lineRef.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
    }
  }, [selectedLine, docId, page]);

  const viewSource = ({ doc, page: sourcePage, line }: Evidence, origin: HTMLButtonElement) => {
    citationRef.current = origin;
    setDocId(doc); setPage(sourcePage); setSelectedLine(line);
    if (doc === docId && sourcePage === page && line === selectedLine) lineRef.current?.focus();
  };
  const returnToFinding = () => {
    citationRef.current?.focus({ preventScroll: true });
    citationRef.current?.scrollIntoView({ block: "center" });
    clearCitation();
  };
  const selectDoc = (id: string) => { setDocId(id); setPage(1); clearCitation(); };

  async function approve(role: Approval["role"]) {
    if (!result) return;
    setApproving(true); setError("");
    try {
      const next = await send({ action: "approve", matterId: result.matterId, role, key: result.demoApproval ? role + "-demo" : key });
      setApprovals(next.approvals); setCertificate(next.certificate ?? undefined); setKey("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Approval failed."); }
    finally { setApproving(false); }
  }

  function download() {
    if (!certificate) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(certificate, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url; link.download = "kavach-" + result?.matterId + ".json"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  const doc = result?.raw.find(item => item.id === docId);
  const lines = doc?.pages[page - 1] ?? [];
  const routing = result?.routing;
  const remoteCalls = (result?.cloud.length ?? 0) + (result?.codex?.externalCallAttempts ?? 0) +
    (result?.decider.projectedBytes ? 1 : 0) + (result?.adviser.projectedBytes ? 1 : 0);
  const local = comparison ? 0 : routing ? Math.round((routing.tasks.length - routing.cloudCount) * 100 / routing.tasks.length) : 0;
  const findings = result?.checks.filter(isFinding) ?? [];
  const visibleChecks = showAll || !findings.length ? result?.checks ?? [] : findings;
  const initialFinding = findings.find(check => check.claimed !== undefined);
  const rawComparison = comparison && !!result?.synthetic;
  const analyst = approvals.find(item => item.role === "analyst");
  const manager = approvals.find(item => item.role === "manager");
  const bodyReady = result && doc && routing;
  const canCompare = !!result?.synthetic;

  return (
    <main className="shell">
      <header className="masthead">
        <div className="mast-inner">
          <div className="identity"><ShieldCheck size={25} aria-hidden="true" /><span className="wordmark">Kavach</span><span className="mast-caption">Verification workspace</span></div>
          <div className="local"><span /> Local workspace</div>
        </div>
      </header>
      <div className="title-row">
        <div><h1>Dossier workbench</h1><p>Review source evidence, exceptions and sign-off.</p></div>
        <ChoiceBar label="Comparison mode" name="comparison" value={rawComparison ? "without" : "with"}
          onChange={value => setComparison(value === "without")}
          choices={[
            { value: "with", label: "With Kavach" },
            { value: "without", label: "Without Kavach", disabled: !canCompare || busy },
          ]} />
      </div>
      <form className="toolbar" onSubmit={event => {
        event.preventDefault();
        if (rawComparison) setComparison(false);
        else void run(scenario, mode, custom);
      }}>
        <label className="control">Matter<select value={scenario} disabled={busy || approving} onChange={event => {
          const next = event.target.value as Scenario;
          setScenario(next); setComparison(false); setError(""); setKey(""); clearCitation();
          if (next === "custom") setMode("ONPREM_ONLY");
        }}><option value="loan">NBFC · Loan underwriting</option><option value="tender">Tender · Contract audit</option>
          <option value="tender-8412">Tender · File #8,412</option><option value="custom">Custom dossier</option></select></label>
        <label className="control">Processing policy<select value={mode} disabled={busy || approving} onChange={event => {
          setMode(event.target.value as Residency); setComparison(false); setError(""); setKey(""); clearCitation();
        }}><option value="ONPREM_ONLY">On-prem only</option><option value="CLOUD_ALLOWED" disabled={scenario === "custom"}>Cloud allowed</option></select></label>
        <Button type="submit" size="lg" disabled={busy || approving || (scenario === "custom" && !custom.trim())}>
          {busy ? <><LoaderCircle className="spinner" aria-hidden="true" /> Verifying…</> : <>{rawComparison ? "Back to verification" : "Verify dossier"} <ArrowRight aria-hidden="true" /></>}
        </Button>
      </form>

      <section className="metrics" aria-label="Dossier metrics">
        <Stat title={rawComparison ? "Undetected findings" : "Findings"} value={result ? String(findings.length) : "—"} hint={rawComparison ? "Verification bypassed" : "Exceptions and rejections"} alert={findings.length > 0} />
        <Stat title={rawComparison ? "Raw exposure risk" : "Raw data sent"} value={result ? rawComparison ? result.bytes + " B" : result.vaultProof.rawBytesSentExternal + " B" : "—"} hint={rawComparison ? "Simulation" : "External raw data"} alert={rawComparison} />
        <Stat title="Masked identifiers" value={result ? String(rawComparison ? 0 : result.vaultProof.piiEntitiesMaskedCount) : "—"} hint={rawComparison ? "Raw baseline" : "Unique vault entries"} />
        <Stat title="Estimated savings" value={routing ? rawComparison ? "0.0%" : routing.savingsPercent.toFixed(1) + "%" : "—"} hint={routing ? cost.format((rawComparison ? routing.baselinePaise : routing.routedPaise) / 100) + " routed estimate" : "Modeled inference cost"} />
      </section>
      {!result && error && <p className="error" role="alert">{error}</p>}
      {scenario === "custom" && <section className="custom-entry"><label htmlFor="dossier-text">Custom text or JSON dossier</label>
        <textarea id="dossier-text" value={custom} maxLength={200000} onChange={event => { setCustom(event.target.value); setError(""); }}
          placeholder={"Separate text documents with a line containing ---\nFor deterministic checks use fields such as CFADS=18000000 and DEBT_SERVICE=10000000."} disabled={busy || approving} />
        <small>Plain text accepts form-feed page breaks. JSON supports document pages, named entities, dated clauses and exact claim references.</small>
      </section>}

      {bodyReady && <nav className="jump-nav" aria-label="Jump to workbench section">
        <a href="#source-dossier">Source</a><a href="#privacy-routing">Privacy</a><a href="#decision-report">Decision</a>
      </nav>}
      {bodyReady ? <div className="panes" aria-busy={busy}>
        <section className="pane sources" id="source-dossier">
          <div className="pane-head"><h2>Source dossier</h2><span className="caps">{result.synthetic ? "Synthetic matter" : "Custom matter"}</span></div>
          <p className="pane-intro">Original documents and highlighted sensitive values.</p>
          <div className="section-title"><h3>Documents ({result.raw.length})</h3><span>{result.asOf}</span></div>
          <nav className="doc-list" aria-label="Source documents">
            {result.raw.map(item => <button key={item.id} type="button" onClick={() => selectDoc(item.id)} aria-current={docId === item.id ? "true" : undefined}>
              <span className="document-icon" aria-hidden="true" /><span>{item.title}</span><small>{item.pages.length} {item.pages.length === 1 ? "pg" : "pgs"}</small></button>)}
          </nav>
          <div className="section-title"><h3>Raw source</h3>
            {doc.pages.length > 1 ? <select aria-label="Source page" value={page} onChange={event => { setPage(Number(event.target.value)); clearCitation(); }}>{doc.pages.map((_, i) => <option key={i} value={i + 1}>Page {i + 1}</option>)}</select> : <span>Page 1</span>}
          </div>
          {selectedLine !== undefined && <div className="citation-location">
            <span>Page {page}, line {selectedLine}</span>
            <Button variant="ghost" size="xs" onClick={returnToFinding}><ArrowLeft aria-hidden="true" /> Back to finding</Button>
          </div>}
          <div className="code raw-code" aria-label="Raw source lines" tabIndex={0}>
            {lines.map((line, i) => <div className={selectedLine === i + 1 ? "source-line active-line" : "source-line"} key={i}
              ref={selectedLine === i + 1 ? lineRef : undefined} tabIndex={selectedLine === i + 1 ? -1 : undefined}>
              <span aria-hidden="true">{String(i + 1).padStart(2, "0")}</span><code>{rawHighlight(line)}</code>
            </div>)}
          </div>
          <div className="pane-foot"><span>{lines.length} lines</span><span><mark>Highlighted PII / MNPI</mark></span></div>
        </section>

        <section className="pane privacy" id="privacy-routing">
          <div className="pane-head"><h2>Privacy &amp; routing</h2></div>
          <p className="pane-intro">{rawComparison ? "Raw cloud AI comparison · simulated" : "Masking and routing stay within the policy boundary."}</p>
          <div className="section-title"><h3>{rawComparison ? "Hypothetical raw payload" : "Vault-masked source"}</h3><span>{rawComparison ? "Simulated" : "Local preview"}</span></div>
          {rawComparison && <p className="callout alert-text">Residency violation risk. Raw identifiers would reach the external model.</p>}
          <div className="code masked-code" aria-label={rawComparison ? "Hypothetical raw cloud payload" : "Vault-masked source lines"} tabIndex={0}>
            {lines.map((line, i) => <div className="source-line" key={i}><span aria-hidden="true">{String(i + 1).padStart(2, "0")}</span>
              <code>{rawComparison ? rawHighlight(line) : line.masked.split(/(\[[A-Z]+_\d+\])/).map((part, index) => part.startsWith("[") ? <b key={index}>{part}</b> : part)}</code></div>)}
          </div>
          <div className="section-title"><h3>Planned routing split</h3><strong>{local}% local</strong></div>
          <Bars local={local} />
          <div className="legend"><span><i />Local model tier</span><strong>{local}%</strong></div>
          <div className="legend external"><span><i />Frontier model tier</span><strong>{100 - local}%</strong></div>
          <div className="two-col telemetry">
            <div><h3>Modeled costs</h3><dl><div><dt>All frontier</dt><dd>{cost.format(routing.baselinePaise / 100)}</dd></div>
              <div><dt>Routed</dt><dd>{cost.format((rawComparison ? routing.baselinePaise : routing.routedPaise) / 100)}</dd></div>
              <div><dt>Saved</dt><dd>{cost.format((rawComparison ? 0 : routing.savingsPaise) / 100)}</dd></div>
              <div><dt>Faster by</dt><dd>{((rawComparison ? 0 : routing.latencyImprovementMs) / 1000).toFixed(2)} s est.</dd></div></dl></div>
            <div><h3>Execution trace</h3><dl><div><dt>External attempts</dt><dd>{rawComparison ? "0 (simulation)" : remoteCalls}</dd></div>
              <div><dt>Raw bytes</dt><dd>{rawComparison ? "0 (simulation)" : result.vaultProof.rawBytesSentExternal}</dd></div>
              <div><dt>Local model tasks</dt><dd>{rawComparison ? 0 : result.localRoutes.executed}</dd></div>
              <div><dt>Projected bytes</dt><dd>{rawComparison ? 0 : result.vaultProof.projectedExternalBytesAttempted}</dd></div>
              {!rawComparison && result.gateway && <div><dt>Local gateway</dt><dd>{result.gateway.state}</dd></div>}
            </dl></div>
          </div>
          {!rawComparison && <Task><TaskTrigger>Planned task assignments</TaskTrigger><TaskContent><p>{routing.estimateBasis}</p><ol>{routing.tasks.map(task =>
            <li key={task.kind}><span>{task.kind}</span><small>{result.localRoutes.state === "completed" && result.localRoutes.classifications[task.kind] ? result.localRoutes.classifications[task.kind] : task.model}</small></li>)}</ol></TaskContent></Task>}
        </section>

        <section className="pane decision" id="decision-report">
          <div className="pane-head"><h2>Decision report</h2><span className="caps">{rawComparison ? "Baseline" : certificate ? "Released" : "Draft"}</span></div>
          <p className="pane-intro matter-title">{result.title}</p>
          {rawComparison ? <>
            <p className="callout alert-text"><strong>Unverified draft</strong> · Arithmetic, source grounding and amendment checks are bypassed in this simulation.</p>
            <div className="section-title"><h3>Assertions passed through</h3></div>
            <div className="baseline-list">{result.draftClaims.map(claim => <code key={claim.id}>{claim.quote}</code>)}</div>
          </> : <>
            <div className={findings.length ? "callout alert-text" : "callout good-text"}>
              {findings.length ? <TriangleAlert aria-hidden="true" size={21} /> : <CheckCircle2 aria-hidden="true" size={21} />}
              <div><strong>{result.decision.disposition === "HOLD" ? "Hold for review" : "Ready for review"}</strong>
                <p>{findings.length} {findings.length === 1 ? "finding" : "findings"} across {result.checks.length} checks</p></div>
            </div>
            {result.restoredNames.length > 0 && <p className="restored-names">{result.restoredNames.map(item => item.name).filter(name => !result.title.includes(name)).join(" · ")}</p>}
            <div className="findings-toolbar">
              <ChoiceBar label="Filter verifier checks" name="checks" value={showAll || !findings.length ? "all" : "exceptions"}
                onChange={value => { setShowAll(value === "all"); clearCitation(); }}
                choices={[
                  { value: "exceptions", label: "Exceptions " + findings.length, disabled: !findings.length },
                  { value: "all", label: "All checks " + result.checks.length },
                ]} />
            </div>
            <div className="check-list" key={String(showAll)} aria-label="Verifier findings">
              {visibleChecks.map((check, index) => <details className="check" key={check.id + index} open={initialFinding === check || undefined}>
                <summary>{isFinding(check) ? <TriangleAlert className="alert-text check-icon" size={15} aria-hidden="true" /> : <CheckCircle2 className="good-text check-icon" size={15} aria-hidden="true" />}
                  <span className="check-name">{check.label === "UNSUPPORTED" ? "Unsupported claim" : check.label}</span><strong>{format(check.computed, check.unit)}</strong>
                  <ChevronDown className="check-chevron" size={15} aria-hidden="true" /></summary>
                <div className="finding-details">
                  <span className={isFinding(check) ? "status alert-text" : "status good-text"}>{label(check.status)}</span>
                  <p>{check.note}</p>
                  {check.claimed !== undefined && <div className="finding-figures">
                    <div><small>Computed</small><b>{format(check.computed, check.unit)}</b></div>
                    <div><small>Claimed</small><b>{format(check.claimed, check.unit)}</b></div>
                  </div>}
                  {check.citations.length > 0 && <div className="citations" aria-label="Source locations">{check.citations.map((source, i) =>
                    <Button variant="outline" size="xs" className="citation" key={i} onClick={event => viewSource(source, event.currentTarget)} title={source.quote}>
                      {result.raw.find(item => item.id === source.doc)?.title ?? source.doc} <span>p{source.page} · l{source.line}</span>
                    </Button>)}</div>}
                </div>
              </details>)}
            </div>
            <Task className="task model"><TaskTrigger>Advisory decision model</TaskTrigger><TaskContent>
              {result.gateway ? <>
                <p><strong>Gateway adviser</strong>{("model" in result.adviser) && " · " + result.adviser.model} · {result.adviser.state}</p>
                {result.adviser.state === "accepted" && <p>{result.adviser.opinion.recommendation} · {result.adviser.opinion.evidenceIds.join(", ")}
                  {result.adviser.opinion.contradictsPolicy && " · conflicts with deterministic checks"}</p>}
              </> : <>
              <p><strong>Perplexity Decider</strong> · {result.decider.model} · {result.decider.state}</p>
              {result.decider.probability !== undefined && <p>Selected probability {(result.decider.probability * 100).toFixed(1)}%</p>}
              {result.decider.state === "accepted" && <p>{result.decider.opinion.recommendation} · {result.decider.opinion.evidenceIds.join(", ")}</p>}
              {result.local && <p><strong>Local decision model</strong> · {result.local.model} · {result.local.state}</p>}
              <p><strong>Local routing batch</strong> · {result.localRoutes.model ?? result.localRoutes.tier} · {result.localRoutes.state}</p>
              {result.local?.state === "accepted" && <p>{result.local.opinion.recommendation} · {result.local.opinion.evidenceIds.join(", ")}{result.local.opinion.contradictsPolicy && " · conflicts with deterministic checks"}</p>}
              {result.codex && <p><strong>Codex CLI frontier</strong> · {result.codex.model} · {result.codex.state} · synthetic fixtures only</p>}
              {result.codex?.state === "completed" && <>
                <p>{result.codex.usage.inputTokens.toLocaleString()} input tokens · {result.codex.usage.outputTokens.toLocaleString()} output tokens</p>
                {result.codex.tasks.map(item => <p key={item.task}>{item.task} · {item.state === "accepted"
                  ? item.opinion.recommendation + " · " + item.opinion.evidenceIds.join(", ") : "abstained"}</p>)}
              </>}
              {result.cloud.map(item => <p key={item.task}>{item.task} · {item.result.model} · {item.result.state}</p>)}
              </>}
            </TaskContent></Task>
            <div className="section-title"><h3>Sign-off</h3><span>{result.demoApproval ? "Demo identities" : "Local credentials"}</span></div>
            {error && <p className="error" role="alert">{error}</p>}
            {!result.demoApproval && !certificate && <label className="approval-key">Approval key<input type="password" autoComplete="off" value={key} onChange={event => setKey(event.target.value)} /></label>}
            <ol className="approvals" aria-label="Approval sequence">
              <li data-stage={analyst ? "done" : "current"} aria-current={!analyst ? "step" : undefined}>
                <span className="step-number">{analyst ? "✓" : "1"}</span>
                <div><strong>Analyst</strong><small>{analyst ? "Draft submitted" : "Submit the reviewed draft"}</small>
                  {!analyst && <Button size="sm" disabled={approving || busy || (!key && !result.demoApproval)} onClick={() => void approve("analyst")}>{approving ? "Submitting…" : "Submit analyst draft"}</Button>}</div>
              </li>
              <li data-stage={manager ? "done" : analyst ? "current" : "waiting"} aria-current={analyst && !manager ? "step" : undefined}>
                <span className="step-number">{manager ? "✓" : "2"}</span>
                <div><strong>Manager</strong><small>{manager ? "Report released" : analyst ? "Sign off on the report" : "Awaiting analyst draft"}</small>
                  {analyst && !manager && <Button size="sm" disabled={approving || busy || (!key && !result.demoApproval)} onClick={() => void approve("manager")}>{approving ? "Signing off…" : "Manager sign-off"}</Button>}</div>
              </li>
            </ol>
            <div className="section-title"><h3>SHA-256 certificate</h3><span>{certificate ? "Approved record" : "Draft hash"}</span></div>
            <code className="hash">{certificate?.sha256 ?? result.provisionalHash}</code>
            {certificate ? <div className="export-actions">
              <Button variant="outline" onClick={download}><ArrowDownToLine aria-hidden="true" /> Download JSON</Button>
              <Button variant="outline" onClick={() => window.print()}><Printer aria-hidden="true" /> Print / Save PDF</Button>
            </div> : <p className="export-hint">Exports unlock after manager sign-off.</p>}
          </>}
        </section>
      </div> : <section className="empty" role="status">
        {busy ? <LoaderCircle className="spinner" aria-hidden="true" /> : <span className="document-icon" aria-hidden="true" />}
        <h2>{busy ? "Verifying dossier" : error ? "Verification paused" : "Ready to verify"}</h2>
        <p>{busy ? mode === "CLOUD_ALLOWED" ? "Checking evidence and waiting for configured advisory models." : "Checking evidence inside the local workspace."
          : scenario === "custom" && !custom.trim() ? "Paste source text or JSON to start a custom review."
          : error ? "Resolve the issue above, then retry."
          : mode === "CLOUD_ALLOWED" ? "Verify dossier to run with the selected policy. Configured external models may be contacted."
          : completed ? "Select Verify dossier to apply the new settings." : "Select Verify dossier to inspect source evidence."}</p>
      </section>}

      {completed?.result.namedReview && !busy && <AssignedReview send={send}
        create={(key, manager) => run(scenario, mode, custom, { key, manager })} />}

      <footer className="flow"><strong>Verification flow</strong><ol>{stages.map((stage, index) => <li key={stage}><span>{index + 1}</span>{stage}</li>)}</ol>
        <span className="flow-state">{rawComparison ? "Simulation" : certificate ? "✓ Released" : result ? "Draft verified" : "Awaiting dossier"}</span></footer>

      {result && certificate && !rawComparison && <article className="print-dossier">
        <h1>Kavach · Decision dossier</h1><h2>{result.title}</h2><p>{result.restoredNames.map(item => item.name).join(" · ")}</p><p>{result.decision.disposition} · As of {result.asOf}</p>
        <table><thead><tr><th>Finding</th><th>Computed</th><th>Status</th><th>Evidence</th></tr></thead>
          <tbody>{result.checks.map((check, i) => <tr key={i}><td>{check.label}</td><td>{format(check.computed, check.unit)}</td><td>{check.status}</td>
            <td>{check.citations.map(c => c.doc + " p" + c.page + " l" + c.line).join("; ")}</td></tr>)}</tbody></table>
        <h2>Four-eyes sign-off</h2>{approvals.map(item => <p key={item.role}>{item.identity} · {item.at}</p>)}
        <h2>SHA-256</h2><code>{certificate.sha256}</code><p>Input hash</p><code>{certificate.record.inputHash}</code>
      </article>}
    </main>
  );
}
