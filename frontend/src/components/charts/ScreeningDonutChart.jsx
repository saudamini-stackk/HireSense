import { useState } from 'react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import ChartCard from './ChartCard';
import ChartTooltip from './ChartTooltip';

export default function ScreeningDonutChart({
  distribution = [],
  measuredParsing,
  baselinePct = 71,
}) {
  const [activeIndex, setActiveIndex] = useState(null);

  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const total = distribution.reduce((sum, item) => sum + item.value, 0);
  const nonZeroSlices = distribution.filter((item) => item.value > 0);
  const activeItem = activeIndex !== null ? nonZeroSlices[activeIndex] : null;

  return (
    <ChartCard
      title="Application status breakdown"
      subtitle="Shortlisted, waitlisted, rejected, and manual review counts (excludes pending assignments)"
    >
      <div className="donut-layout" onMouseLeave={() => setActiveIndex(null)}>
        <div className="donut-wrap" onMouseLeave={() => setActiveIndex(null)}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart onMouseLeave={() => setActiveIndex(null)}>
              <Pie
                data={nonZeroSlices}
                dataKey="value"
                nameKey="name"
                innerRadius={52}
                outerRadius={72}
                paddingAngle={3}
                cornerRadius={3}
                stroke="none"
                isAnimationActive={!prefersReduced}
                animationDuration={550}
                onMouseLeave={() => setActiveIndex(null)}
              >
                {nonZeroSlices.map((entry, idx) => (
                  <Cell
                    key={entry.name}
                    fill={entry.color}
                    fillOpacity={activeIndex === null || activeIndex === idx ? 1 : 0.35}
                    onMouseEnter={() => setActiveIndex(idx)}
                    style={{ cursor: 'pointer', transition: 'fill-opacity 150ms ease' }}
                  />
                ))}
              </Pie>
              <Tooltip content={<ChartTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="donut-center">
            <strong>{activeItem ? activeItem.value : total}</strong>
            <small>{activeItem ? activeItem.name : 'Applications'}</small>
          </div>
        </div>

        <div className="ringlegend">
          {distribution.map((item) => {
            const pct = total ? Math.round((item.value / total) * 100) : 0;
            const activeSliceIdx = nonZeroSlices.findIndex((s) => s.name === item.name);
            const isHighlighted = activeSliceIdx !== -1 && activeIndex === activeSliceIdx;
            return (
              <div
                key={item.name}
                className={`donut-row${isHighlighted ? ' active' : ''}`}
                onMouseEnter={() => {
                  if (activeSliceIdx !== -1) setActiveIndex(activeSliceIdx);
                }}
                onMouseLeave={() => setActiveIndex(null)}
              >
                <i className="dot" style={{ '--c': item.color }} />
                <span>{item.name}</span>
                <b>{item.value}</b>
                <span className="donut-pct">{pct}%</span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="quality-row">
        <div>
          <b>Confidence-threshold pass rate (≥ 0.60)</b>
          <div className="small">
            {measuredParsing
              ? `${measuredParsing.cleanly_parsed}/${measuredParsing.total_evaluated} synthetic resumes ≥ 0.60 · Historical baseline: ${baselinePct}% (not equivalent)`
              : `Historical case study baseline: ${baselinePct}%`}
          </div>
        </div>
        <b style={{ fontSize: '20px', fontVariantNumeric: 'tabular-nums' }}>
          {measuredParsing ? `${measuredParsing.measured_success_rate_pct}%` : '—'}
        </b>
      </div>
    </ChartCard>
  );
}
