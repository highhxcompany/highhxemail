"use client";

export default function ConfirmModal({ open, title, description, confirmLabel = "Confirm", danger = false, onConfirm, onCancel }) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
      <div className="absolute inset-0 bg-ink/50 backdrop-blur-sm" onClick={onCancel} />
      <div className="relative bg-white rounded-2xl shadow-2xl w-full max-w-sm p-6 animate-[fadeIn_0.15s_ease-out]">
        <h2 className="font-display font-semibold text-lg mb-2">{title}</h2>
        {description && <p className="text-sm text-slate-450 mb-6 leading-relaxed">{description}</p>}
        <div className="flex justify-end gap-3">
          <button className="btn-secondary text-sm" onClick={onCancel}>
            Cancel
          </button>
          <button
            className={`text-sm font-semibold px-4 py-2.5 rounded-xl text-white transition-colors ${
              danger ? "bg-red-500 hover:bg-red-600" : "bg-ember-500 hover:bg-ember-600"
            }`}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
