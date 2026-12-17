import Icon from './Icon';
import Badge from './ui/Badge';
import AnimatedCounter from './charts/AnimatedCounter';

export default function KpiCard({
  label,
  value,
  suffix = '',
  meta,
  icon,
  black = false,
  badge,
  badgeVariant = 'baseline',
  onClick,
  ariaLabel,
}) {
  const isNumeric = typeof value === 'number' && !Number.isNaN(value);
  const interactiveProps = onClick
    ? {
        role: 'button',
        tabIndex: 0,
        'aria-label': ariaLabel || label,
        onClick,
        onKeyDown: (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onClick();
          }
        },
      }
    : {};

  return (
    <div
      className={`card kpi${black ? ' black' : ''}${onClick ? ' kpi-clickable' : ''}`}
      {...interactiveProps}
    >
      <div className="klabel">
        <span>{label}</span>
        <Icon name={icon} />
      </div>
      <div className="big">
        {isNumeric ? <AnimatedCounter value={value} suffix={suffix} /> : value}
      </div>
      <div className="kpi-foot">
        <div className="meta">{meta}</div>
        {badge && (
          <Badge variant={badgeVariant} dark={black}>
            {badge}
          </Badge>
        )}
      </div>
    </div>
  );
}
