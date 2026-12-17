import Badge from '../ui/Badge';

export default function ChartCard({
  title,
  subtitle,
  badge,
  badgeVariant = 'preview',
  controls,
  children,
  footer,
}) {
  return (
    <div className="card">
      <div className="cardhead">
        <div>
          <h2>{title}</h2>
          {subtitle && <div className="subtle">{subtitle}</div>}
        </div>
        <div className="chart-header-right">
          {badge && <Badge variant={badgeVariant}>{badge}</Badge>}
          {controls}
        </div>
      </div>
      {children}
      {footer}
    </div>
  );
}
