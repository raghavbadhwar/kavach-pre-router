"use client";

import { useState } from "react";
import type { Approval, Certificate } from "../../lib/kavach/pipeline";
import type { AuditRecord } from "../../lib/kavach/audit";
import { Button } from "./button";
import { Task, TaskContent, TaskTrigger } from "./task";

type Row = { id: string; expires: number; state: string };
type Detail = { record: AuditRecord; certificate: Certificate | null; approvals: Approval[] };
type Decision = Pick<Detail, "certificate" | "approvals">;

export function downloadAudit(certificate: Certificate, matterId: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(certificate, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "kavach-" + matterId + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

export function AssignedReview({ send, create }: {
  send(payload: unknown): Promise<unknown>;
  create(key: string, manager: string): Promise<void>;
}) {
  const [role, setRole] = useState<Approval["role"]>("analyst");
  const [key, setKey] = useState("");
  const [manager, setManager] = useState("");
  const [matters, setMatters] = useState<Row[]>();
  const [selected, setSelected] = useState<{ id: string; detail: Detail }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function clear() { setMatters(undefined); setSelected(undefined); setError(""); }

  async function request(action: "queue" | "resume" | "approve", id?: string) {
    setBusy(true); setError("");
    try {
      const data = await send({ action, role, key, ...(id && { matterId: id }) });
      if (action === "queue") { setMatters((data as { matters: Row[] }).matters); setSelected(undefined); }
      else if (action === "resume" && id) setSelected({ id, detail: data as Detail });
      else if (selected) setSelected({ ...selected, detail: { ...selected.detail, ...data as Decision } });
    } catch (error) {
      clear();
      setError(error instanceof Error ? error.message : "Review unavailable.");
    } finally {
      setBusy(false);
    }
  }

  const canApprove = selected && !selected.detail.approvals.some(item => item.role === role) &&
    (role === "analyst" || selected.detail.approvals.some(item => item.role === "analyst"));
  return <Task className="task">
    <TaskTrigger>Assigned reviews</TaskTrigger>
    <TaskContent>
      <label className="approval-key">Role<select aria-label="Review role" value={role} disabled={busy} onChange={event => {
        setRole(event.target.value as Approval["role"]); setKey(""); clear();
      }}><option value="analyst">Analyst</option><option value="manager">Manager</option></select></label>
      <label className="approval-key">Personal key or site assertion<input type="password" autoComplete="off" value={key} disabled={busy}
        onChange={event => { setKey(event.target.value); clear(); }} /></label>
      <Button variant="outline" disabled={busy || !key} onClick={() => void request("queue")}>Open my queue</Button>
      {role === "analyst" && <>
        <label className="approval-key">Manager identity<input type="text" value={manager}
          onChange={event => setManager(event.target.value)} /></label>
        <Button variant="outline" disabled={busy || !key || !manager} onClick={() => void create(key, manager)}>
          Verify and assign selected dossier
        </Button>
      </>}
      {error && <p className="error" role="alert">{error}</p>}
      {matters?.length === 0 && <p>No assigned reviews.</p>}
      {matters && matters.length > 0 && <ul>{matters.map(row => <li key={row.id}>
        <Button variant="outline" size="sm" disabled={busy} onClick={() => void request("resume", row.id)}>
          {row.id.slice(0, 8)} · {row.state.replaceAll("-", " ")}
        </Button>
      </li>)}</ul>}
      {selected && <>
        <p><strong>Policy version</strong> {selected.detail.record.policyVersion}</p>
        <pre>{JSON.stringify(selected.detail.record.deterministicChecks, null, 2)}</pre>
        {canApprove && <Button disabled={busy} onClick={() => void request("approve", selected.id)}>
          {role === "analyst" ? "Submit draft" : "Sign off"}
        </Button>}
        {selected.detail.certificate && <>
          <code className="hash">{selected.detail.certificate.sha256}</code>
          <Button variant="outline" onClick={() => {
            if (selected.detail.certificate) downloadAudit(selected.detail.certificate, selected.id);
          }}>Download audit JSON</Button>
        </>}
      </>}
    </TaskContent>
  </Task>;
}
