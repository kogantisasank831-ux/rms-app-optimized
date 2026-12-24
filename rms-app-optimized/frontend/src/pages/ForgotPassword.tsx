import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import type { ApiError } from "../api/client";
import { requestPasswordReset } from "../api/endpoints/auth";
import { PRODUCT_NAME } from "../brand";
import { CareersBrandPanel, Ic, Icon, StaffBrandPanel } from "../components/brand";

/** Ask for a reset link. `careers` shows the candidate version; both use the same endpoint. */
export default function ForgotPassword({ careers = false }: { careers?: boolean }) {
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const signIn = careers ? "/careers/login" : "/login";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await requestPasswordReset(email.trim());
      setSentTo(email.trim());
    } catch (err) {
      setError((err as ApiError).message ?? "Could not send the link");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-split">
      {careers ? <CareersBrandPanel /> : <StaffBrandPanel />}
      <div className="auth-panel">
        <div className="inner">
          <div className="auth-form">
            {sentTo ? (
              <div role="status">
                <h2>Check your email</h2>
                <p className="sub">
                  If <b>{sentTo}</b> has an account, a link to choose a new password is on its way.
                  It can take a few minutes. Check your spam folder too.
                </p>
                <p className="auth-alt">
                  Wrong address? <a href="#retry" onClick={(e) => { e.preventDefault(); setSentTo(null); }}>Try another email</a>
                </p>
              </div>
            ) : (
              <>
                <h2>Forgot your password?</h2>
                <p className="sub">Enter your email and we will send you a link to choose a new one.</p>
                <form onSubmit={onSubmit} style={{ marginTop: 20 }}>
                  <div style={{ marginBottom: 16 }}>
                    <label htmlFor="forgot-email">{careers ? "Email" : "Work email"}</label>
                    <div className="auth-field">
                      <Icon path={Ic.mail} size={16} />
                      <input id="forgot-email" type="email" value={email} autoComplete="username" placeholder={careers ? "you@example.com" : "you@company.com"} onChange={(e) => setEmail(e.target.value)} required />
                    </div>
                  </div>
                  {error && <p className="error-text" role="alert" style={{ marginTop: 0 }}>{error}</p>}
                  <button type="submit" className="auth-primary" disabled={submitting}>
                    {submitting ? "Sending…" : "Send reset link"}
                  </button>
                </form>
              </>
            )}
            <p className="auth-alt"><Link to={signIn}>← Back to sign in</Link></p>
          </div>
        </div>
        <footer className="auth-footer">© 2026 {PRODUCT_NAME}</footer>
      </div>
    </div>
  );
}
