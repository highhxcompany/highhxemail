import Link from "next/link";

export const metadata = { title: "Terms of Service — WarmUp" };

export default function TermsPage() {
  return (
    <div className="min-h-screen bg-slate-50">
      <nav className="max-w-3xl mx-auto px-4 py-6">
        <Link href="/" className="text-xl font-semibold text-ink font-display font-semibold">⚡ WarmUp</Link>
      </nav>
      <main className="max-w-3xl mx-auto px-4 pb-16 prose prose-slate">
        <h1 className="text-3xl font-bold mb-6">Terms of Service</h1>
        <p className="text-slate-500">
          Placeholder — replace with real legal copy (acceptable use, billing terms, liability,
          termination) before launch. Required alongside the Privacy Policy for Google OAuth
          verification of the <code>gmail.modify</code> / <code>gmail.send</code> scopes — see{" "}
          <code>docs/google-oauth-verification.md</code>.
        </p>
      </main>
    </div>
  );
}
