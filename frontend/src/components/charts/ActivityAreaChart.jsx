import { useMemo } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import ChartCard from './ChartCard';
import ChartTooltip from './ChartTooltip';

export default function ActivityAreaChart({ activitySeries = [] }) {
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const data = useMemo(
    () =>
      activitySeries.map((item) => ({
        label: item.label,
        Received: item.received,
        Shortlisted: item.shortlisted,
      })),
    [activitySeries]
  );

  const totalReceived = data.reduce((sum, item) => sum + item.Received, 0);
  const totalShortlisted = data.reduce((sum, item) => sum + item.Shortlisted, 0);
  const rate = totalReceived ? Math.round((totalShortlisted / totalReceived) * 100) : 0;
  const maxVal = Math.max(4, ...data.map((d) => d.Received));

  return (
    <ChartCard
      title="Application activity"
      subtitle="Applications received vs. shortlisted over recorded dates"
      footer={
        <div className="legend">
          <div className="legend-items">
            <span>
              <i className="square" />
              Received ({totalReceived})
            </span>
            <span>
              <i className="square alt" />
              Shortlisted ({totalShortlisted})
            </span>
          </div>
          <span>Shortlist rate: {rate}%</span>
        </div>
      }
    >
      <div className="chart-box">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 8, right: 10, left: -18, bottom: 0 }}>
            <defs>
              <linearGradient id="receivedFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#171717" stopOpacity={0.16} />
                <stop offset="100%" stopColor="#171717" stopOpacity={0.01} />
              </linearGradient>
              <linearGradient id="shortlistedFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#8c877d" stopOpacity={0.14} />
                <stop offset="100%" stopColor="#8c877d" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
            <XAxis
              dataKey="label"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#7c776e', fontSize: 11 }}
              dy={6}
            />
            <YAxis
              allowDecimals={false}
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#88837b', fontSize: 11 }}
              domain={[0, maxVal + 1]}
            />
            <Tooltip
              content={<ChartTooltip />}
              cursor={{ stroke: '#c7c2b9', strokeWidth: 1, strokeDasharray: '3 3' }}
            />
            <Area
              type="monotone"
              dataKey="Received"
              stroke="#171717"
              strokeWidth={2}
              fill="url(#receivedFill)"
              activeDot={{ r: 4, fill: '#171717', stroke: '#fdfcf9', strokeWidth: 2 }}
              isAnimationActive={!prefersReduced}
              animationDuration={480}
            />
            <Area
              type="monotone"
              dataKey="Shortlisted"
              stroke="#7e7970"
              strokeWidth={2}
              strokeDasharray="4 4"
              fill="url(#shortlistedFill)"
              activeDot={{ r: 4, fill: '#7e7970', stroke: '#fdfcf9', strokeWidth: 2 }}
              isAnimationActive={!prefersReduced}
              animationDuration={480}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
