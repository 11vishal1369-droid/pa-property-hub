import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { History, Upload } from "lucide-react";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { api, errMsg, fmtDateTime } from "../lib/api";

const mb = (b) => `${(b / 1048576).toFixed(1)} MB`;

export function IntroVideo({ edit }) {
  const [d, setD] = useState(null);
  const [file, setFile] = useState(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef(null);
  const load = useCallback(() => api.get("/banners/intro-video").then((r) => setD(r.data)), []);
  useEffect(() => { load(); }, [load]);
  const send = async (url, form, msg) => {
    setBusy(true);
    try { await api.post(url, form); toast.success(msg); setFile(null); setReason(""); if (input.current) input.current.value = ""; load(); }
    catch (e) { toast.error(await errMsg(e)); } finally { setBusy(false); }
  };
  const upload = () => { const f = new FormData(); f.append("file", file); f.append("reason", reason); send("/banners/intro-video", f, "Intro video updated in the app"); };
  const restore = (v) => { const r = window.prompt(`Reason for restoring version ${v.version}?`); if (!r) return; const f = new FormData(); f.append("reason", r); send(`/banners/intro-video/${v.id}/restore`, f, `Version ${v.version} is now the app intro video`); };
  if (!d) return null;
  const cur = d.current;
  return (
    <section className="pa-card mb-6 p-4" data-testid="intro-video-section">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-heading font-semibold">APK intro video</h2>
          <p className="text-xs text-slate-500">Plays when the app opens. The app reads it from Firestore <code className="tabular rounded bg-slate-100 px-1">{d.firestore_path}</code>, so a new video shows without an APK update.</p>
        </div>
        {cur && <span className="text-xs text-slate-500" data-testid="intro-video-current-meta">Version {cur.version} · {cur.file_name} · {mb(cur.size_bytes)} · {fmtDateTime(cur.published_at || cur.uploaded_at)}</span>}
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,320px)_1fr]">
        {cur ? <video src={cur.url} controls className="aspect-[9/16] max-h-80 w-full rounded-md bg-black object-contain" data-testid="intro-video-player" />
          : <div className="flex h-40 items-center justify-center rounded-md border border-dashed border-slate-300 text-sm text-slate-400" data-testid="intro-video-empty">No intro video set from the panel yet</div>}
        <div className="space-y-3">
          {edit && (d.firebase_enabled ? (
            <div className="space-y-2" data-testid="intro-video-upload">
              <input ref={input} type="file" accept="video/mp4,video/webm,video/quicktime" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block text-sm" data-testid="intro-video-file" />
              <Input placeholder="Reason for change (required)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="intro-video-reason" />
              <Button disabled={!file || reason.trim().length < 3 || busy} onClick={upload} className="bg-[#EA580C] hover:bg-[#c2410c]" data-testid="intro-video-upload-button">
                <Upload className="mr-1.5 h-4 w-4" />{busy ? "Uploading…" : cur ? "Replace video" : "Upload video"}</Button>
              <p className="text-xs text-slate-400">MP4, WebM or MOV, up to 100 MB. Previous videos are kept below.</p>
            </div>
          ) : <p className="text-sm text-amber-700" data-testid="intro-video-disabled">Firebase is not configured on this server.</p>)}
          {d.history.length > 0 && (
            <div data-testid="intro-video-history">
              <p className="mb-1 flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500"><History className="h-3.5 w-3.5" />History</p>
              <ul className="divide-y divide-slate-100 text-sm">{d.history.map((v) => (
                <li key={v.id} className="flex items-center justify-between gap-2 py-1.5" data-testid={`intro-video-version-${v.version}`}>
                  <span className="min-w-0 truncate">v{v.version} · {v.file_name} · {fmtDateTime(v.uploaded_at)} · {v.uploaded_by}{v.current && <b className="ml-1 text-emerald-700">· current</b>}</span>
                  <span className="flex shrink-0 gap-2"><a href={v.url} target="_blank" rel="noopener noreferrer" className="text-xs text-blue-700 underline">Open</a>
                    {edit && !v.current && d.firebase_enabled && <button className="text-xs text-blue-700 underline" onClick={() => restore(v)} data-testid={`intro-video-restore-${v.version}`}>Make current</button>}</span>
                </li>))}</ul>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
