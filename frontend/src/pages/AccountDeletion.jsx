import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Check, X } from "lucide-react";
import { Tabs, TabsList, TabsTrigger } from "../components/ui/tabs";
import { Button } from "../components/ui/button";
import { PageHeader } from "../components/Common";
import { StatusBadge } from "../components/StatusBadge";
import { useDialog } from "../components/FormDialog";
import { useAuth } from "../context/AuthContext";
import { api, fmtDateTime } from "../lib/api";

const Match = ({ ok }) => <span className={`ml-1 text-[10px] font-semibold ${ok ? "text-emerald-700" : "text-amber-700"}`}>{ok ? "matches" : "differs from record"}</span>;

function Row({ r, edit, act }) {
  return (
    <tr className="border-b border-slate-100 align-top text-sm" data-testid={`deletion-row-${r.id}`}>
      <td className="px-3 py-3"><p className="tabular text-xs text-[#1E3A8A]">{r.id}</p><p className="text-xs text-slate-500">{fmtDateTime(r.created_at)}</p></td>
      <td className="px-3 py-3"><p className="font-medium">{r.full_name}<Match ok={r.name_matches} /></p><p className="text-xs text-slate-500">Record: {r.account_name}</p></td>
      <td className="px-3 py-3">{r.email}<Match ok={r.email_matches} /></td>
      <td className="px-3 py-3 tabular">{r.account_code}</td>
      <td className="px-3 py-3 tabular">{r.mobile}{r.phone_verified && <span className="ml-1 text-[10px] font-semibold text-emerald-700">OTP verified</span>}</td>
      <td className="px-3 py-3"><StatusBadge value={r.status} testid={`deletion-status-${r.id}`} />
        {r.decided_at && <p className="mt-1 text-xs text-slate-500">{r.decided_by} · {fmtDateTime(r.decided_at)}<br />{r.decision_reason}</p>}</td>
      <td className="px-3 py-3">
        {edit && r.status === "pending" && <div className="flex gap-2">
          <Button size="sm" className="bg-[#B91C1C] hover:bg-[#991B1B]" onClick={() => act(r, "approve")} data-testid={`deletion-approve-${r.id}`}><Check className="mr-1 h-3.5 w-3.5" />Approve</Button>
          <Button size="sm" variant="outline" onClick={() => act(r, "reject")} data-testid={`deletion-reject-${r.id}`}><X className="mr-1 h-3.5 w-3.5" />Reject</Button>
        </div>}
      </td>
    </tr>
  );
}

export default function AccountDeletion() {
  const { can } = useAuth();
  const edit = can("account_deletion", "edit");
  const [role, setRole] = useState("tenant");
  const [status, setStatus] = useState("");
  const [d, setD] = useState(null);
  const [dialog, openDialog] = useDialog();
  const load = useCallback(() => api.get("/deletion-requests", { params: { role, status } }).then((r) => setD(r.data)), [role, status]);
  useEffect(() => { load(); }, [load]);
  const act = (r, a) => openDialog({
    title: a === "approve" ? `Approve deletion of ${r.account_code}?` : `Reject deletion request ${r.id}?`,
    description: a === "approve" ? "The account is blocked in the app and personal details are hidden. Payment and agreement records are kept as the law requires. This cannot be undone." : "The account stays as it is.",
    confirmLabel: a === "approve" ? "Approve & delete" : "Reject request", danger: a === "approve",
    onSubmit: async (_, reason) => { await api.post(`/deletion-requests/${r.id}/${a}`, { reason }); toast.success(a === "approve" ? "Request approved, account blocked" : "Request rejected"); load(); },
  });
  return (
    <div data-testid="account-deletion-page">
      <PageHeader title="Account Deletion Requests" subtitle="Requests submitted from the website after OTP verification of the registered mobile number" />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Tabs value={role} onValueChange={setRole}>
          <TabsList className="bg-white shadow-sm ring-1 ring-slate-200">
            <TabsTrigger value="tenant" data-testid="deletion-tab-tenant">Tenant Requests{d?.pending?.tenant ? ` (${d.pending.tenant})` : ""}</TabsTrigger>
            <TabsTrigger value="owner" data-testid="deletion-tab-owner">Owner Requests{d?.pending?.owner ? ` (${d.pending.owner})` : ""}</TabsTrigger>
          </TabsList>
        </Tabs>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-9 rounded-md border border-slate-200 bg-white px-3 text-sm" data-testid="deletion-status-filter">
          <option value="">All statuses</option><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
        </select>
      </div>
      <div className="pa-card overflow-x-auto">
        <table className="w-full min-w-[900px]" data-testid="deletion-table">
          <thead><tr className="border-b border-slate-200 bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
            {["Request", "Full name", "Email ID", role === "tenant" ? "Tenant ID" : "Owner ID", "Mobile", "Status", ""].map((h) => <th key={h} className="px-3 py-2 font-semibold">{h}</th>)}</tr></thead>
          <tbody>{!d ? <tr><td colSpan={7} className="p-8 text-center text-slate-400">Loading…</td></tr>
            : !d.items.length ? <tr><td colSpan={7} className="p-8 text-center text-slate-400" data-testid="deletion-empty">No {role} deletion requests</td></tr>
              : d.items.map((r) => <Row key={r.id} r={r} edit={edit} act={act} />)}</tbody>
        </table>
      </div>
      {dialog}
    </div>
  );
}
