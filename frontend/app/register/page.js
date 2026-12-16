"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, setTokens } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({ email: "", password: "", full_name: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await api.post("/auth/register", form);
      const { data } = await api.post("/auth/login", { email: form.email, password: form.password });
      setTokens(data.access_token, data.refresh_token);
      router.push("/dashboard");
    } catch (err) {
      setError(err.response?.data?.detail || "Registration failed");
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
            <h1 className="font-display font-semibold text-xl">Create an account</h1>
            <p className="text-sm text-slate-450 mt-1">Start warming up your first mailbox.</p>
          </div>
          {error && <p className="text-red-600 text-sm bg-red-50 rounded-lg px-3 py-2">{error}</p>}
          <div>
            <label className="block text-xs font-medium text-slate-450 mb-1.5 uppercase tracking-wide font-mono">Full name</label>
            <input className="input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-450 mb-1.5 uppercase tracking-wide font-mono">Email</label>
            <input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-450 mb-1.5 uppercase tracking-wide font-mono">Password</label>
            <input className="input" type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          </div>
          <button className="btn-primary w-full" disabled={loading} type="submit">
            {loading ? "Creating…" : "Create account"}
          </button>
          <p className="text-sm text-slate-450 text-center">
            Already have an account? <Link className="text-ember-600 font-semibold" href="/login">Log in</Link>
          </p>
        </form>
      </div>
    </div>
  );
}
