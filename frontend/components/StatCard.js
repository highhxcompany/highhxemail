export default function StatCard({ label, value, sub, accent }) {
  const accentClass = accent === "mint" ? "text-mint-600" : accent === "ember" ? "text-ember-600" : "text-ink";
  return (
    <div className="card">
      <p className="eyebrow">{label}</p>
      <p className={`font-mono font-semibold text-3xl mt-2 ${accentClass}`}>{value}</p>
      {sub && <p className="text-xs text-slate-450 mt-1">{sub}</p>}
    </div>
  );
}
