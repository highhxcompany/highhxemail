"use client";
import { useEffect, useState } from "react";
import {
  ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from "recharts";
import Navbar from "@/components/Navbar";
import StatCard from "@/components/StatCard";
import { StatCardSkeleton, ChartCardSkeleton } from "@/components/Skeleton";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";

export default function DashboardPage() {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  useEffect(() => {
    api
      .get("/statistics/dashboard")
      .then(({ data }) => setSummary(data))
      .catch((err) => toast.error(err.response?.data?.detail || "Failed to load dashboard"))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div>
      <Navbar />
      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-10 space-y-8">
        <div>
          <p className="eyebrow text-ember-500 mb-1">Overview</p>
          <h1 className="font-display font-semibold text-2xl sm:text-3xl">Dashboard</h1>
        </div>

        {loading && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <StatCardSkeleton key={i} />
              ))}
            </div>
            <ChartCardSkeleton />
          </>
        )}

        {!loading && summary && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <StatCard label="Mailboxes" value={summary.total_mailboxes} />
              <StatCard label="Active warm-ups" value={summary.active_warmup_jobs} accent="mint" />
              <StatCard label="Sent today" value={summary.emails_sent_today} />
              <StatCard label="Replies today" value={summary.replies_received_today} />
              <StatCard label="Inbox rate (7d)" value={`${summary.inbox_rate_7d}%`} accent="mint" />
              <StatCard label="Spam rate (7d)" value={`${summary.spam_rate_7d}%`} accent="ember" />
            </div>

            {summary.mailboxes.map((mb) => (
              <div key={mb.mailbox_id} className="card overflow-x-auto">
                <div className="flex items-center justify-between mb-5 min-w-[280px]">
                  <div>
                    <h2 className="font-display font-medium">{mb.email_address}</h2>
                    <p className="text-xs text-slate-450 mt-1 font-mono">
                      Health <span className="text-ember-600 font-semibold">{mb.health_score}</span>/100
                      &nbsp;·&nbsp; Reply rate {mb.reply_rate_7d}%
                    </p>
                  </div>
                </div>
                <div className="min-w-[480px]">
                  <ResponsiveContainer width="100%" height={220}>
                    <LineChart data={mb.daily_series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E8E9F0" />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fontFamily: "var(--font-mono)" }} stroke="#5B6478" />
                      <YAxis tick={{ fontSize: 11, fontFamily: "var(--font-mono)" }} stroke="#5B6478" />
                      <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #E8E9F0", fontFamily: "var(--font-body)" }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Line type="monotone" dataKey="emails_sent" stroke="#5B6478" strokeWidth={2} name="Sent" dot={false} />
                      <Line type="monotone" dataKey="landed_inbox" stroke="#16C79A" strokeWidth={2} name="Inbox" dot={false} />
                      <Line type="monotone" dataKey="landed_spam" stroke="#FF5D2E" strokeWidth={2} name="Spam" dot={false} />
                      <Line type="monotone" dataKey="replies_received" stroke="#4C3AA0" strokeWidth={2} name="Replies" dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            ))}

            {summary.mailboxes.length === 0 && (
              <div className="card text-center text-slate-450 py-12">
                No mailboxes connected yet. Head to{" "}
                <a className="text-ember-600 font-semibold" href="/mailboxes">Mailboxes</a> to connect Gmail.
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
