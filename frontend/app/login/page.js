"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, setTokens } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const { data } = await api.post("/auth/login", { email, password });
      setTokens(data.access_token, data.refresh_token);
      router.push("/dashboard");
    } catch (err) {
      setError(err.response?.data?.detail || "Login failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center px-4 bg-ink">
      <div className="w-full max-w-sm">
        <Link href="/" className="font-display font-semibold text-white text-lg block text-center mb-8">
          WarmUp
        </Link>
        <form onSubmit={handleSubmit} className="bg-white rounded-2xl p-8 space-y-5 shadow-2xl">
          <div>
            <h1 className="font-display font-semibold text-xl">Log in</h1>
            <p className="text-sm text-slate-450 mt-1">Welcome back — let's check your mailboxes.</p>
          </div>
          {error && <p className="text-red-600 text-sm bg-red-50 rounded-lg px-3 py-2">{error}</p>}
          <div>
            <label className="block text-xs font-medium text-slate-450 mb-1.5 uppercase tracking-wide font-mono">Email</label>
            <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-450 mb-1.5 uppercase tracking-wide font-mono">Password</label>
            <input className="input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <button className="btn-primary w-full" disabled={loading} type="submit">
            {loading ? "Logging in…" : "Log in"}
          </button>
          <p className="text-sm text-slate-450 text-center">
            No account? <Link className="text-ember-600 font-semibold" href="/register">Register</Link>
          </p>
        </form>
      </div>
    </div>
  );
}
