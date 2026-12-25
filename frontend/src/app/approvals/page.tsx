"use client";

import React, { useCallback, useEffect, useState } from "react";
import TopNav from "@/components/TopNav";
import { api, type WorkflowItem } from "@/lib/api";

const WORKFLOW_ROLES = ["Creator", "Manager", "Authorised Reviewer", "Administrator"];

export default function ApprovalsPage() {
  const [items, setItems] = useState<WorkflowItem[]>([]);
  const [orgId, setOrgId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const load = useCallback(async () => {
    const org = window.localStorage.getItem("sanket_org_id") || "";
    setOrgId(org);
    setLoading(true);
    setErrorMsg("");
    if (!org || !window.localStorage.getItem("sanket_session_token")) {
      setItems([]);
      setErrorMsg("Sign in (top right) to view your organisation's approval queue.");
      setLoading(false);
      return;
    }
    try {
      const list = await api.listWorkflowItems(org);
      setItems(Array.isArray(list) ? list : []);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load approval queue");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(item: WorkflowItem, decision: "approve" | "approve_with_warnings" | "reject") {
    setBusyId(item.item_id);
    setErrorMsg("");
    setStatusMsg("");
    try {
      const email = window.localStorage.getItem("sanket_user_email") || "";
      const storedRole = window.localStorage.getItem("sanket_user_role") || "";
      const updated = await api.recordApprovalDecision(item.item_id, orgId, {
        user_id: email || "unknown-user",
        user_name: email || "Unknown user",
        user_role: WORKFLOW_ROLES.includes(storedRole) ? storedRole : "Creator",
        decision,
      });
      setItems((prev) => prev.map((i) => (i.item_id === updated.item_id ? updated : i)));
      setStatusMsg(`'${updated.title}' is now ${updated.status}.`);
    } catch (err: any) {
      setErrorMsg(err?.message || "Decision failed (your role may not permit approvals)");
    } finally {
      setBusyId("");
    }
  }

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-100">
      <TopNav active="approvals" onAuthChange={load} />
      <main className="mx-auto max-w-6xl px-5 py-8">
        <span className="font-mono text-xs font-semibold text-indigo-400">PAGE 04 · APPROVAL WORKFLOW</span>
        <h1 className="mt-1 text-2xl font-bold text-white md:text-3xl">Approval Queue</h1>
        <p className="mt-2 text-sm text-slate-400">
          Workflow items for {orgId || "your organisation"}, from the backend approval workflow.
        </p>

        {errorMsg && <div className="mt-4 rounded-xl border border-red-800/60 bg-red-950/60 px-4 py-3 text-xs text-red-300">{errorMsg}</div>}
        {statusMsg && <div className="mt-4 rounded-xl border border-emerald-800/60 bg-emerald-950/40 px-4 py-3 text-xs text-emerald-300">{statusMsg}</div>}

        <div className="mt-6 space-y-3">
          {loading ? (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-6 text-sm text-slate-400">Loading approval queue...</div>
          ) : !items.length ? (
            <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-6 text-sm text-slate-400">
              No workflow items for this organisation yet.
            </div>
          ) : (
            items.map((item) => (
              <article key={item.item_id} className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="font-bold text-white">{item.title}</h2>
                    <p className="mt-1 font-mono text-[11px] text-slate-400">
                      {item.brand_id} · v{item.current_version} · by {item.created_by}
                      {item.has_high_risk_claims ? " · HIGH-RISK CLAIMS" : ""}
                    </p>
                  </div>
                  <span className="rounded-full bg-slate-800 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-slate-200">
                    {item.status}
                  </span>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <button type="button" disabled={busyId === item.item_id} onClick={() => decide(item, "approve")}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50">
                    Approve
                  </button>
                  <button type="button" disabled={busyId === item.item_id} onClick={() => decide(item, "approve_with_warnings")}
                    className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50">
                    Approve with Warnings
                  </button>
                  <button type="button" disabled={busyId === item.item_id} onClick={() => decide(item, "reject")}
                    className="rounded-lg bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-600 disabled:opacity-50">
                    Reject
                  </button>
                </div>
              </article>
            ))
          )}
        </div>
      </main>
    </div>
  );
}
