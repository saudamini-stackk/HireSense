import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import ChartCard from './ChartCard';
import ChartTooltip from './ChartTooltip';

export default function DepartmentJobsChart({ departments = [] }) {
  const prefersReduced =
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const chartData = departments.map((d) => ({
    department: d.department,
    Active: d.active,
    Closed: d.closed,
  }));

  return (
    <ChartCard
      title="Openings by department"
      subtitle="Active and closed vacancies per department"
    >
      <div className="chart-box" style={{ height: '190px' }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
            <XAxis
              dataKey="department"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#7c776e', fontSize: 11.5 }}
            />
            <YAxis
              allowDecimals={false}
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#88837b', fontSize: 11 }}
            />
            <Tooltip
              content={<ChartTooltip />}
              cursor={{ fill: 'rgba(21, 21, 21, 0.04)' }}
            />
            <Bar
              dataKey="Active"
              stackId="jobs"
              fill="#171717"
              radius={[4, 4, 0, 0]}
              barSize={30}
              isAnimationActive={!prefersReduced}
              animationDuration={450}
            />
            <Bar
              dataKey="Closed"
              stackId="jobs"
              fill="#c7c2b9"
              radius={[4, 4, 0, 0]}
              barSize={30}
              isAnimationActive={!prefersReduced}
              animationDuration={450}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
