import { useState } from "react";
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { confirmOtp, otpError, sendOtp } from "./firebasePhone";


async function submitDeletion(body) {
  const r = await fetch("/api/public/account-deletion", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => null);
  if (!r.ok || !d) throw new Error(typeof d?.detail === "string" ? d.detail : "Could not submit the request. Please try again.");
  return d;
}

const EMPTY = { full_name: "", email: "", account_id: "", mobile: "" };

function Field({ label, name, value, onChange, disabled, ...rest }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium text-[#0b1b3f]">{label}</span>
      <input name={name} value={value} onChange={(e) => onChange(name, e.target.value)} disabled={disabled} required
        className="w-full rounded-xl border border-[#0b1b3f]/15 bg-white px-4 py-3 text-[#16213a] outline-none transition-shadow focus:border-[#2350d8] focus:shadow-[0_0_0_3px_rgba(35,80,216,0.15)] disabled:bg-slate-50"
        data-testid={`delete-${name}-input`} {...rest} />
    </label>
  );
}

export default function DeleteAccountPage({ role }) {
  const idLabel = role === "tenant" ? "Tenant ID" : "Owner ID";
  const [f, setF] = useState(EMPTY);
  const [step, setStep] = useState("form");
  const [otp, setOtp] = useState("");
  const [conf, setConf] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");
  const set = (k, v) => setF((x) => ({ ...x, [k]: k === "mobile" ? v.replace(/\D/g, "").slice(-10) : v }));
  const valid = f.full_name.trim().length > 1 && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim()) && f.account_id.trim() && /^[6-9]\d{9}$/.test(f.mobile);

  const verify = async (e) => {
    e.preventDefault(); setErr("");
    if (!valid) return setErr(`Please fill in your full name, a valid email, your ${idLabel} and a 10-digit mobile number.`);
    setBusy(true);
    try { setConf(await sendOtp(f.mobile, "delete-verify-otp")); setStep("otp"); }
    catch (x) { setErr(otpError(x)); } finally { setBusy(false); }
  };
  const submit = async (e) => {
    e.preventDefault(); setErr(""); setBusy(true);
    try {
      const id_token = await confirmOtp(conf, otp.trim());
      const r = await submitDeletion({ role, ...f, id_token });
      setDone(r.message); setStep("done");
    } catch (x) { setErr(x.code ? otpError(x) : x.message); } finally { setBusy(false); }
  };

  return (
    <div data-testid={`delete-${role}-account-page`}>
      <header className="legal-hero">
        <div className="site-wrap mx-auto max-w-2xl py-14">
          <p className="site-eyebrow site-eyebrow-light">Account</p>
          <h1 className="site-display hero-title mt-4 text-4xl sm:text-5xl" data-testid="delete-title">Delete {role === "tenant" ? "Tenant" : "Owner"} Account</h1>
          <p className="mt-3 text-[#c9d6f5]">Request permanent deletion of your Propertys Available {role} account. We'll confirm it's you with an OTP sent to your registered mobile number.</p>
        </div>
      </header>
      <div className="site-wrap py-12">
        <div className="legal-sheet mx-auto max-w-2xl">
          {step === "done" ? (
            <div className="py-6 text-center" data-testid="delete-success">
              <CheckCircle2 className="mx-auto h-14 w-14 text-emerald-600" />
              <p className="mt-4 text-lg font-medium text-[#0b1b3f]" data-testid="delete-success-message">{done}</p>
            </div>
          ) : (
            <form onSubmit={step === "form" ? verify : submit} className="space-y-5" data-testid="delete-form">
              <Field label="Full Name" name="full_name" value={f.full_name} onChange={set} disabled={step !== "form"} autoComplete="name" />
              <Field label="Email ID" name="email" type="email" value={f.email} onChange={set} disabled={step !== "form"} autoComplete="email" />
              <Field label={idLabel} name="account_id" value={f.account_id} onChange={set} disabled={step !== "form"} placeholder={role === "tenant" ? "e.g. TEN100002" : "e.g. OWN100002"} />
              <Field label="Registered Mobile Number" name="mobile" value={f.mobile} onChange={set} disabled={step !== "form"} inputMode="numeric" placeholder="10-digit mobile number" />
              {step === "otp" && (
                <div className="rounded-2xl bg-[#e8eefc] p-4" data-testid="delete-otp-step">
                  <p className="text-sm text-[#2b3852]">We sent a 6-digit OTP to +91 {f.mobile}.</p>
                  <input value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" autoFocus placeholder="Enter OTP"
                    className="mt-3 w-full rounded-xl border border-[#0b1b3f]/15 bg-white px-4 py-3 text-lg tracking-[0.4em] outline-none focus:border-[#2350d8]" data-testid="delete-otp-input" />
                  <button type="button" className="mt-2 text-sm text-[#2350d8] underline" onClick={() => { setStep("form"); setOtp(""); setErr(""); }} data-testid="delete-change-details">Change details or resend OTP</button>
                </div>
              )}
              {err && <p className="flex items-start gap-2 rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700" data-testid="delete-error"><ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />{err}</p>}
              <button id="delete-verify-otp" type="submit" disabled={busy || (step === "otp" && otp.length !== 6)}
                className="role-btn role-owner w-full justify-center disabled:opacity-60" data-testid={step === "form" ? "delete-verify-otp-button" : "delete-submit-button"}>
                {busy ? "Please wait…" : step === "form" ? "Verify OTP" : "Verify & submit deletion request"}
              </button>
              <p className="text-xs text-[#5b6b8c]">Payment and agreement records are kept as required by law. All other personal details are removed.</p>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
