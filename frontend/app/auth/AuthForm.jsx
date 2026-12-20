"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getCurrentUser, loginUser, registerUser } from "@/lib/api";

export default function AuthForm({ mode }) {
  const router = useRouter();
  const registering = mode === "signup";
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const token = window.localStorage.getItem("supply_agent_token");
    if (!token) {
      setChecking(false);
      return;
    }
    getCurrentUser()
      .then((user) => {
        window.localStorage.setItem("supply_agent_user", JSON.stringify(user));
        router.replace("/");
      })
      .catch(() => {
        window.localStorage.removeItem("supply_agent_token");
        window.localStorage.removeItem("supply_agent_user");
        setChecking(false);
      });
  }, [router]);

  const update = (event) => setForm((current) => ({ ...current, [event.target.name]: event.target.value }));

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = registering
        ? await registerUser(form)
        : await loginUser({ email: form.email, password: form.password });
      window.localStorage.setItem("supply_agent_token", result.access_token);
      window.localStorage.setItem("supply_agent_user", JSON.stringify(result.user));
      router.replace(registering ? "/setup" : "/");
    } catch (requestError) {
      setError(requestError.name === "AbortError" ? "The login service took too long to respond. Check that the backend is running and try again." : requestError.message);
    } finally {
      setBusy(false);
    }
  }

  if (checking) return <main className="auth-page"><section className="auth-card auth-checking">Checking your session...</section></main>;

  return <main className="auth-page"><section className="auth-card">
    <span className="auth-mark">SC</span>
    <p className="eyebrow">Supply agent</p>
    <h1>{registering ? "Create your account" : "Welcome back"}</h1>
    <p className="auth-copy">Your suppliers, orders, decisions, and history stay in your account.</p>
    <form onSubmit={submit}>
      {registering && <label>Name<input name="name" value={form.name} onChange={update} required /></label>}
      <label>Email<input name="email" type="email" value={form.email} onChange={update} required /></label>
      <label>Password<input name="password" type="password" value={form.password} onChange={update} required minLength={registering ? 8 : undefined} /></label>
      {error && <p className="auth-error">{error}</p>}
      <button className="primary-button" disabled={busy}>{busy ? "Please wait..." : registering ? "Create account" : "Log in"}</button>
    </form>
    <p className="auth-switch-text">{registering ? "Already have an account?" : "New user?"} <a href={registering ? "/login" : "/signup"}>{registering ? "Log in" : "Create an account"}</a></p>
  </section></main>;
}
