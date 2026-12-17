export default function ChartTooltip({ active, payload, label, unit = '' }) {
  if (!active || !payload || !payload.length) return null;

  return (
    <div className="chart-tooltip">
      {label && <div className="chart-tooltip-title">{label}</div>}
      {payload.map((entry) => (
        <div className="chart-tooltip-row" key={entry.name}>
          <span>{entry.name}</span>
          <b>
            {entry.value}
            {unit}
          </b>
        </div>
      ))}
    </div>
  );
}
