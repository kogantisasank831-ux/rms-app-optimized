import { type FormEvent, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import type { ApiError } from "../api/client";
import { resetPassword } from "../api/endpoints/auth";
import { useAuth } from "../auth/AuthContext";
import { PRODUCT_NAME } from "../brand";
import { CareersBrandPanel, Ic, Icon, StaffBrandPanel } from "../components/brand";

/** Opened from the emailed link. The token is after "#", so it is never sent to the web server. */
export default function ResetPassword({ careers = false }: { careers?: boolean }) {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get("token");
  const { logout } = useAuth();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [show, setShow] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const signIn = careers ? "/careers/login" : "/login";
  const forgot = careers ? "/careers/forgot-password" : "/forgot-password";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (password !== confirm) { setError("The two passwords do not match."); return; }
    setError(null);
    setSubmitting(true);
    try {
      await resetPassword(token ?? "", password);
      logout(); // sessions opened with the old password no longer work
      setDone(true);
    } catch (err) {
      setError((err as ApiError).message ?? "Could not change your password");
    } finally {
      setSubmitting(false);
    }
  }

  function field(id: string, label: string, value: string, set: (v: string) => void) {
    return (
      <div style={{ marginBottom: 16 }}>
        <label htmlFor={id}>{label}</label>
        <div className="auth-field">
          <Icon path={Ic.lock} size={16} />
          <input id={id} type={show ? "text" : "password"} value={value} autoComplete="new-password" minLength={8} onChange={(e) => set(e.target.value)} required />
          <button type="button" className="toggle" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}><Icon path={show ? Ic.eyeOff : Ic.eye} size={16} /></button>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-split">
      {careers ? <CareersBrandPanel /> : <StaffBrandPanel />}
      <div className="auth-panel">
        <div className="inner">
          <div className="auth-form">
            {done ? (
              <div role="status">
                <h2>Password changed</h2>
                <p className="sub">Sign in with your new password. Any other devices have been signed out.</p>
                <p className="auth-alt"><Link to={signIn}>Go to sign in →</Link></p>
              </div>
            ) : !token ? (
              <>
                <h2>This link is incomplete</h2>
                <p className="sub">Open the link from your email again, or request a new one.</p>
                <p className="auth-alt"><Link to={forgot}>Request a new link</Link></p>
              </>
            ) : (
              <>
                <h2>Choose a new password</h2>
                <p className="sub">Use at least 8 characters.</p>
                <form onSubmit={onSubmit} style={{ marginTop: 20 }}>
                  {field("reset-new", "New password", password, setPassword)}
                  {field("reset-confirm", "Type it again", confirm, setConfirm)}
                  {error && <p className="error-text" role="alert" style={{ marginTop: 0 }}>{error}</p>}
                  <button type="submit" className="auth-primary" disabled={submitting}>
                    {submitting ? "Saving…" : "Change password"}
                  </button>
                </form>
                <p className="auth-alt"><Link to={forgot}>Request a new link</Link></p>
              </>
            )}
          </div>
        </div>
        <footer className="auth-footer">© 2026 {PRODUCT_NAME}</footer>
      </div>
    </div>
  );
}
