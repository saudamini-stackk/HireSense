export function Skeleton({ width = '100%', height = 16, style }) {
  return (
    <div
      className="skeleton"
      style={{ width, height, ...style }}
      aria-hidden="true"
    />
  );
}

export function KpiSkeletonGrid({ count = 4 }) {
  return (
    <div className="kpis">
      {Array.from({ length: count }).map((_, idx) => (
        <div className="card kpi" key={idx}>
          <Skeleton width="55%" height={12} />
          <Skeleton width="36%" height={30} style={{ margin: '14px 0 8px' }} />
          <Skeleton width="72%" height={11} />
        </div>
      ))}
    </div>
  );
}

export function CardsSkeletonGrid({ count = 4 }) {
  return (
    <div className="job-grid">
      {Array.from({ length: count }).map((_, idx) => (
        <div className="card" key={idx} style={{ display: 'grid', gap: '12px' }}>
          <Skeleton width="30%" height={12} />
          <Skeleton width="62%" height={20} />
          <Skeleton width="85%" height={13} />
          <Skeleton width="100%" height={48} />
        </div>
      ))}
    </div>
  );
}
