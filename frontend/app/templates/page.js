"use client";
import { useEffect, useState } from "react";
import Navbar from "@/components/Navbar";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";

export default function TemplatesPage() {
  const [counts, setCounts] = useState(null);
  const [preview, setPreview] = useState(null);
  const [generating, setGenerating] = useState(false);
  const toast = useToast();

  useEffect(() => {
    api.get("/templates/count").then(({ data }) => setCounts(data)).catch(() => {});
  }, []);

  async function generatePreview() {
    setGenerating(true);
    try {
      const { data } = await api.get("/templates/preview");
      setPreview(data);
    } catch (err) {
      toast.error(err.response?.data?.detail || "Failed to generate preview");
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div>
      <Navbar />
      <main className="max-w-4xl mx-auto px-4 sm:px-6 py-10 space-y-6">
        <div>
          <p className="eyebrow text-ember-500 mb-1">Content engine</p>
          <h1 className="font-display font-semibold text-2xl sm:text-3xl">Email templates</h1>
        </div>

        {counts && (
          <div className="card">
            <p className="text-sm text-slate-450 mb-4">
              Total fragments in corpus: <span className="font-mono font-semibold text-ink">{counts.total}</span>
            </p>
            <div className="grid grid-cols-3 sm:grid-cols-6 gap-3 text-sm">
              {Object.entries(counts.by_category).map(([cat, n]) => (
                <div key={cat} className="bg-paper rounded-xl p-3 text-center">
                  <p className="text-slate-450 capitalize text-xs">{cat}</p>
                  <p className="font-mono font-semibold mt-0.5">{n}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="card">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-display font-medium">Live preview</h2>
            <button className="btn-primary text-sm px-4 py-2" onClick={generatePreview} disabled={generating}>
              {generating ? "Generating…" : "Generate random email"}
            </button>
          </div>
          {preview && (
            <div className="bg-paper rounded-xl p-5 text-sm whitespace-pre-wrap border border-ink/[0.04]">
              <p className="font-semibold mb-3">Subject: {preview.subject}</p>
              <p className="text-slate-450 leading-relaxed">{preview.body}</p>
            </div>
          )}
          {!preview && <p className="text-slate-450 text-sm">Click the button to see a combinatorially-generated sample.</p>}
        </div>
      </main>
    </div>
  );
}
