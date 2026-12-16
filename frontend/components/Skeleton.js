export function SkeletonBlock({ className = "" }) {
  return <div className={`animate-pulse bg-ink/[0.06] rounded-lg ${className}`} />;
}

export function StatCardSkeleton() {
  return (
    <div className="card">
      <SkeletonBlock className="h-3 w-24 mb-3" />
      <SkeletonBlock className="h-8 w-16" />
    </div>
  );
}

export function ChartCardSkeleton() {
  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <div>
          <SkeletonBlock className="h-4 w-40 mb-2" />
          <SkeletonBlock className="h-3 w-56" />
        </div>
      </div>
      <SkeletonBlock className="h-[220px] w-full" />
    </div>
  );
}

export function TableRowSkeleton({ columns = 6 }) {
  return (
    <tr className="border-b border-ink/[0.04] last:border-0">
      {Array.from({ length: columns }).map((_, i) => (
        <td key={i} className="py-4 px-4">
          <SkeletonBlock className="h-4 w-full max-w-[120px]" />
        </td>
      ))}
    </tr>
  );
}
