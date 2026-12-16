"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Navbar from "@/components/Navbar";
import ConfirmModal from "@/components/ConfirmModal";
import { TableRowSkeleton } from "@/components/Skeleton";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";

const statusStyles = {
  running: "bg-mint-50 text-mint-600",
  paused: "bg-ember-50 text-ember-600",
  stopped: "bg-ink/5 text-slate-450",
};

export default function MailboxesPage() {
  return (
    <Suspense fallback={null}>
      <MailboxesContent />
    </Suspense>
  );
}

function MailboxesContent() {
  const [mailboxes, setMailboxes] = useState([]);
  const [usage, setUsage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [pendingDisconnect, setPendingDisconnect] = useState(null);
  const toast = useToast();
  const searchParams = useSearchParams();
  const router = useRouter();

  async function load({ showSpinner = true } = {}) {
    if (showSpinner) setLoading(true);
    try {
      const [{ data: mbs }, { data: use }] = await Promise.all([
        api.get("/mailboxes"),
        api.get("/billing/usage"),
      ]);
      setMailboxes(mbs);
      setUsage(use);
    } catch (err) {
      toast.error(err.response?.data?.detail || "Failed to load mailboxes");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    if (searchParams.get("checkout") === "success") {
      toast.success("Payment received — your plan is now active.");
      router.replace("/mailboxes");
    }
    if (searchParams.get("connected")) {
      toast.success(`Connected ${searchParams.get("connected")}`);
      router.replace("/mailboxes");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function connectGmail() {
    if (usage && usage.mailboxes_remaining <= 0) {
      toast.error(`You've used all ${usage.mailbox_limit} mailboxes on your plan. Upgrade on the Plan page to connect more.`);
      return;
    }
    try {
      const { data } = await api.get("/gmail/oauth/start");
      window.location.href = data.authorization_url;
    } catch (err) {
      toast.error(err.response?.data?.detail || "Failed to start OAuth flow");
    }
  }

  async function toggleWarmup(mailbox) {
    const action = mailbox.warmup_status === "running" ? "pause" : "start";
    const optimisticStatus = action === "pause" ? "paused" : "running";

    setMailboxes((prev) => prev.map((m) => (m.id === mailbox.id ? { ...m, warmup_status: optimisticStatus } : m)));
    setBusyId(mailbox.id);
    try {
      await api.post(`/mailboxes/${mailbox.id}/warmup/${action}`);
      toast.success(`Warm-up ${action === "pause" ? "paused" : "started"} for ${mailbox.email_address}`);
      load({ showSpinner: false });
    } catch (err) {
      setMailboxes((prev) => prev.map((m) => (m.id === mailbox.id ? { ...m, warmup_status: mailbox.warmup_status } : m)));
      toast.error(err.response?.data?.detail || "Action failed");
    } finally {
      setBusyId(null);
    }
  }

  async function confirmDisconnect() {
    const mailbox = pendingDisconnect;
    setPendingDisconnect(null);
    if (!mailbox) return;

    setBusyId(mailbox.id);
    const previous = mailboxes;
    setMailboxes((prev) => prev.filter((m) => m.id !== mailbox.id));
    try {
      await api.delete(`/mailboxes/${mailbox.id}`);
      toast.success(`Disconnected ${mailbox.email_address}`);
      load({ showSpinner: false });
    } catch (err) {
      setMailboxes(previous);
      toast.error(err.response?.data?.detail || "Failed to disconnect");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <Navbar />
      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-10 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <p className="eyebrow text-ember-500 mb-1">Fleet</p>
            <h1 className="font-display font-semibold text-2xl sm:text-3xl">Mailboxes</h1>
            {usage && (
              <p className="text-sm text-slate-450 mt-1.5 font-mono">
                {usage.mailboxes_used} / {usage.mailbox_limit || 0} used
                {usage.plan_tier ? ` · ${usage.plan_tier} plan` : " · no active plan"}
              </p>
            )}
          </div>
          <button className="btn-primary w-full sm:w-auto" onClick={connectGmail}>
            Connect Gmail
          </button>
        </div>

        {usage && !usage.plan_tier && (
          <div className="card bg-ember-50 border-ember-100 text-ember-700 text-sm">
            You don't have an active plan yet.{" "}
            <a href="/pricing" className="font-semibold underline">Choose a plan</a> to start connecting mailboxes.
          </div>
        )}

        <div className="card overflow-x-auto !p-0">
          <table className="w-full text-sm min-w-[640px]">
            <thead>
              <tr className="text-left text-slate-450 border-b border-ink/[0.06] font-mono text-xs uppercase tracking-wide">
                <th className="py-3.5 px-6">Email</th>
                <th className="py-3.5 px-4">Status</th>
                <th className="py-3.5 px-4">Daily limit</th>
                <th className="py-3.5 px-4">Ramp day</th>
                <th className="py-3.5 px-4">Health</th>
                <th className="py-3.5 px-4"></th>
              </tr>
            </thead>
            <tbody>
              {loading &&
                Array.from({ length: 3 }).map((_, i) => <TableRowSkeleton key={i} columns={6} />)}

              {!loading &&
                mailboxes.map((mb) => (
                  <tr key={mb.id} className="border-b border-ink/[0.04] last:border-0 hover:bg-ink/[0.015] transition-colors">
                    <td className="py-4 px-6 font-medium">{mb.email_address}</td>
                    <td className="py-4 px-4">
                      <span className={`pill ${statusStyles[mb.warmup_status]}`}>{mb.warmup_status}</span>
                    </td>
                    <td className="py-4 px-4 font-mono">{mb.daily_send_limit}/day</td>
                    <td className="py-4 px-4 font-mono">Day {mb.ramp_up_day}</td>
                    <td className="py-4 px-4">
                      <span className={`font-mono font-medium ${mb.health_score >= 70 ? "text-mint-600" : mb.health_score >= 40 ? "text-ember-600" : "text-red-600"}`}>
                        {mb.health_score}
                      </span>
                      <span className="text-slate-450 font-mono text-xs">/100</span>
                    </td>
                    <td className="py-4 px-4">
                      <div className="flex gap-2">
                        <button
                          className="btn-secondary text-xs px-3 py-1.5 disabled:opacity-50"
                          disabled={busyId === mb.id}
                          onClick={() => toggleWarmup(mb)}
                        >
                          {mb.warmup_status === "running" ? "Pause" : "Start"}
                        </button>
                        <button
                          className="text-xs px-3 py-1.5 text-red-500 hover:text-red-600 hover:underline disabled:opacity-50"
                          disabled={busyId === mb.id}
                          onClick={() => setPendingDisconnect(mb)}
                        >
                          Disconnect
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}

              {!loading && mailboxes.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-16 text-center text-slate-450">
                    No mailboxes yet — connect Gmail to start warming one up.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </main>

      <ConfirmModal
        open={!!pendingDisconnect}
        title={`Disconnect ${pendingDisconnect?.email_address ?? ""}?`}
        description="This stops warm-up for this mailbox and removes it from your account. This cannot be undone."
        confirmLabel="Disconnect"
        danger
        onConfirm={confirmDisconnect}
        onCancel={() => setPendingDisconnect(null)}
      />
    </div>
  );
}
