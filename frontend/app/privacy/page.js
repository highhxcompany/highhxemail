import Link from "next/link";

export const metadata = { title: "Privacy Policy — WarmUp" };

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-slate-50">
      <nav className="max-w-3xl mx-auto px-4 py-6">
        <Link href="/" className="text-xl font-semibold text-ink font-display font-semibold">⚡ WarmUp</Link>
      </nav>
      <main className="max-w-3xl mx-auto px-4 pb-16 prose prose-slate">
        <h1 className="text-3xl font-bold mb-6">Privacy Policy</h1>
        <p className="text-slate-500 mb-8">
          Placeholder — replace with real legal copy before submitting for Google OAuth
          verification (see <code>docs/google-oauth-verification.md</code>). At minimum this
          page needs to cover: what Gmail data is accessed (message metadata and content for
          mailboxes you explicitly connect), why (sending/receiving warm-up mail, spam-folder
          rescue, read/star/important tagging), how long it's retained, and how a user requests
          export or deletion (see the in-app Account settings, which call
          <code> GET /api/v1/account/export</code> and <code>DELETE /api/v1/account/me</code>).
        </p>
        <h2 className="text-xl font-semibold mt-8 mb-3">Data we access via Gmail</h2>
        <p className="text-slate-600">
          For each mailbox you connect, we request permission to send mail as that mailbox,
          read mail metadata, and modify labels (move out of spam, mark read/starred/important).
          We never access mailboxes you haven't explicitly connected.
        </p>
        <h2 className="text-xl font-semibold mt-8 mb-3">Data retention</h2>
        <p className="text-slate-600">
          Warm-up message content and statistics are retained while your account is active.
          Deleting your account soft-deletes immediately and hard-deletes after a 30-day grace
          period.
        </p>
      </main>
    </div>
  );
}
