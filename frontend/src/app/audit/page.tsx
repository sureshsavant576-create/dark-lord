"use client";

import React, { useCallback, useEffect, useState } from "react";
import TopNav from "@/components/TopNav";
import { api, type AuditEvent } from "@/lib/api";

export default function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [orgId, setOrgId] = useState("");
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState("");

  const load = useCallback(async () => {
    const org = window.localStorage.getItem("sanket_org_id") || "";
    setOrgId(org);
    setLoading(true);
    setErrorMsg("");
    if (!org || !window.localStorage.getItem("sanket_session_token")) {
      setEvents([]);
      setSummary(null);
      setErrorMsg("Sign in (top right) to view your organisation's audit logs. Access is role-gated by the backend.");
      setLoading(false);
      return;
    }
    try {
      const [logs, sum] = await Promise.all([
        api.getAuditLogs(org),
        api.getAuditSummary(org).catch(() => null),
      ]);
      setEvents(Array.isArray(logs) ? logs : []);
      setSummary(sum);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load audit logs (your role may not permit audit access)");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-100">
      <TopNav active="audit" onAuthChange={load} />
      <main className="mx-auto max-w-6xl px-5 py-8">
        <span className="font-mono text-xs font-semibold text-indigo-400">PAGE 05 · AUDIT &amp; GOVERNANCE</span>
        <h1 className="mt-1 text-2xl font-bold text-white md:text-3xl">Audit Logs</h1>
        <p className="mt-2 text-sm text-slate-400">
          Recorded events for {orgId || "your organisation"}, from the backend audit service.
        </p>

        {summary && (
          <div className="mt-5 flex flex-wrap gap-3 text-xs">
            <span className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-2.5">
              Total events: <strong className="text-white">{summary.total_events ?? events.length}</strong>
            </span>
            {Object.entries(summary.by_severity || {}).map(([sev, count]) => (
              <span key={sev} className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-2.5 font-mono">
                {sev}: <strong className="text-white">{String(count)}</strong>
              </span>
            ))}
          </div>
        )}

        {errorMsg && <div className="mt-4 rounded-xl border border-red-800/60 bg-red-950/60 px-4 py-3 text-xs text-red-300">{errorMsg}</div>}

        <div className="mt-6 overflow-x-auto rounded-2xl border border-slate-800 bg-slate-900/60">
          {loading ? (
            <div className="p-6 text-sm text-slate-400">Loading audit logs...</div>
          ) : !events.length ? (
            <div className="p-6 text-sm text-slate-400">No audit events recorded for this organisation yet.</div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 font-mono text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="px-4 py-3">Time</th>
                  <th className="px-4 py-3">Event</th>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Success</th>
                </tr>
              </thead>
              <tbody>
                {events.map((e) => (
                  <tr key={e.id} className="border-b border-slate-800/60 align-top">
                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-slate-400">{e.timestamp}</td>
                    <td className="px-4 py-2.5 font-mono text-slate-200">{e.event_type}</td>
                    <td className="px-4 py-2.5">{e.severity}</td>
                    <td className="px-4 py-2.5 text-slate-300">{e.user_id} ({e.user_role})</td>
                    <td className="px-4 py-2.5 text-slate-300">{e.action || `${e.resource_type}${e.resource_id ? `/${e.resource_id}` : ""}`}</td>
                    <td className="px-4 py-2.5">{e.success ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </main>
    </div>
  );
}
