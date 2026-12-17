import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import ChartCard from './ChartCard';

function FairnessTooltip({ active, payload, label, mode }) {
  if (!active || !payload || !payload.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;

  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">{label}</div>
      <div className="chart-tooltip-row">
        <span>Shortlisted / Eligible</span>
        <b>
          {row.shortlisted_count} / {row.eligible_count}
        </b>
      </div>
      <div className="chart-tooltip-row">
        <span>Selection rate</span>
        <b>{row.selection_rate_pct}%</b>
      </div>
      {mode === 'parity' && row.parity_ratio_pct !== null && (
        <div className="chart-tooltip-row">
          <span>Parity ratio</span>
          <b>
            {row.parity_ratio_pct}% ({row.status})
          </b>
        </div>
      )}
      {row.small_sample_warning && (
        <div style={{ fontSize: '11px', color: '#f3d79b', marginTop: '4px' }}>
          Small sample (n &lt; 5)
        </div>
      )}
    </div>
  );
}

export function GroupSelectionBarChart({ groupResults = [] }) {
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const data = groupResults.map((g) => ({
    ...g,
    ratePct: g.selection_rate_pct ?? 0,
  }));

  return (
    <ChartCard
      title="Group selection rates"
      subtitle="Shortlisted / completed eligible applications per group"
    >
      <div className="chart-box">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
            <XAxis
              dataKey="group"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#5c5852', fontSize: 11.5 }}
            />
            <YAxis
              domain={[0, 100]}
              unit="%"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#88837b', fontSize: 11 }}
            />
            <Tooltip content={<FairnessTooltip mode="selection" />} cursor={{ fill: 'rgba(21,21,21,0.04)' }} />
            <Bar
              dataKey="ratePct"
              radius={[5, 5, 0, 0]}
              barSize={38}
              isAnimationActive={!prefersReduced}
              animationDuration={480}
            >
              {data.map((entry) => {
                let fill = '#171717';
                if (entry.is_undeclared) fill = '#b5afa4';
                else if (entry.status === 'Breach') fill = '#983d3d';
                else if (entry.status === 'Pass') fill = '#2c5e47';
                return <Cell key={entry.group} fill={fill} />;
              })}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

export function ParityRatioChart({ groupResults = [] }) {
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const declared = groupResults.filter((g) => !g.is_undeclared && g.parity_ratio_pct !== null);

  return (
    <ChartCard
      title="Parity ratio vs. 80% threshold"
      subtitle="Group selection rate divided by highest declared group selection rate"
    >
      <div className="chart-box">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={declared} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
            <XAxis
              dataKey="group"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#5c5852', fontSize: 11.5 }}
            />
            <YAxis
              domain={[0, 105]}
              unit="%"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#88837b', fontSize: 11 }}
            />
            <Tooltip content={<FairnessTooltip mode="parity" />} cursor={{ fill: 'rgba(21,21,21,0.04)' }} />
            <ReferenceLine
              y={80}
              stroke="#983d3d"
              strokeDasharray="4 4"
              strokeWidth={1.5}
              label={{
                value: '80% rule',
                position: 'insideTopRight',
                fill: '#983d3d',
                fontSize: 11,
              }}
            />
            <Bar
              dataKey="parity_ratio_pct"
              radius={[5, 5, 0, 0]}
              barSize={38}
              isAnimationActive={!prefersReduced}
              animationDuration={480}
            >
              {declared.map((entry) => (
                <Cell
                  key={entry.group}
                  fill={entry.status === 'Breach' ? '#983d3d' : '#2c5e47'}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

export function ParityTrendChart({ runs = [] }) {
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const points = [...runs]
    .filter((r) => r.lowest_parity_pct !== null)
    .reverse()
    .map((r) => ({
      code: r.audit_code,
      label: `${r.audit_code} (${r.job_code})`,
      parityPct: r.lowest_parity_pct,
      outcome: r.overall_outcome,
    }));

  if (points.length < 2) return null;

  return (
    <ChartCard
      title="Comparable audit parity trend"
      subtitle="Lowest declared-group parity ratio across recorded audit runs"
    >
      <div className="chart-box" style={{ height: '190px' }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 10, right: 16, left: -16, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
            <XAxis
              dataKey="code"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#5c5852', fontSize: 11 }}
            />
            <YAxis
              domain={[0, 105]}
              unit="%"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#88837b', fontSize: 11 }}
            />
            <Tooltip
              formatter={(value) => [`${value}%`, 'Lowest parity']}
              labelFormatter={(_, payload) => payload?.[0]?.payload?.label || ''}
              contentStyle={{
                background: '#171717',
                border: '1px solid rgba(255,255,255,0.1)',
                borderRadius: '8px',
                color: '#fff',
                fontSize: '12px',
              }}
            />
            <ReferenceLine y={80} stroke="#983d3d" strokeDasharray="4 4" strokeWidth={1.5} />
            <Line
              type="monotone"
              dataKey="parityPct"
              stroke="#171717"
              strokeWidth={2}
              dot={{ r: 4, fill: '#171717', stroke: '#fdfcf9', strokeWidth: 2 }}
              isAnimationActive={!prefersReduced}
              animationDuration={450}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
