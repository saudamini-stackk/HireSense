/**
 * Recruitment Overview dashboard page.
 * Loads live database metrics, job counts, application activity charts, and the latest cohort audit result.
 */

import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiRequest } from '../api/client';
import CandidateTable from '../components/CandidateTable';
import Icon from '../components/Icon';
import KpiCard from '../components/KpiCard';
import PageHeader from '../components/PageHeader';
import ActivityAreaChart from '../components/charts/ActivityAreaChart';
import DepartmentJobsChart from '../components/charts/DepartmentJobsChart';
import ScreeningDonutChart from '../components/charts/ScreeningDonutChart';
import EmptyState from '../components/ui/EmptyState';
import { KpiSkeletonGrid, Skeleton } from '../components/ui/Skeleton';

export default function OverviewPage({ onNavigateStatus }) {
  const navigate = useNavigate();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    apiRequest('/api/dashboard/summary')
      .then((data) => {
        if (!cancelled) {
          setSummary(data);
          setError('');
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Unable to load dashboard metrics.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const fairness = summary?.fairness;
  const fairnessValue = !fairness?.has_audits
    ? 'Not Yet Audited'
    : fairness.latest_lowest_parity_pct !== null
    ? fairness.latest_lowest_parity_pct
    : fairness.latest_outcome;

  return (
    <>
      <PageHeader
        title="Recruitment overview"
        description="Monitor intake volume, screening outcomes, manual review queues, and fairness audits."
        actions={
          <>
            <button
              type="button"
              className="secondary"
              onClick={() => navigate('/fairness-audit')}
            >
              Fairness audit
            </button>
            <button
              type="button"
              className="primary"
              onClick={() => navigate('/resume-intake')}
            >
              <Icon name="plus" /> Import Resumes
            </button>
          </>
        }
      />

      {fairness && fairness.open_investigations_count > 0 && (
        <div className="breach-alert" style={{ marginBottom: '16px' }} role="alert">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Icon name="alert" />
            <span>
              <b>Fairness breach alert:</b> {fairness.open_investigations_count} open breach
              investigation(s) require recruiter review and corrective action.
            </span>
          </div>
          <button
            type="button"
            className="secondary"
            onClick={() => navigate('/fairness-audit#investigations')}
          >
            Inspect investigation
          </button>
        </div>
      )}

      {loading ? (
        <KpiSkeletonGrid count={4} />
      ) : error ? (
        <div className="card" style={{ marginBottom: '16px' }}>
          <EmptyState
            icon="alert"
            title="Could not load live metrics"
            description={error}
          />
        </div>
      ) : (
        <div className="kpis stagger-grid">
          <KpiCard
            label="Unique Candidates"
            value={summary.unique_candidates}
            meta={`${summary.total_applications} total applications · ${summary.active_jobs} active jobs`}
            icon="users"
            black
            onClick={() => onNavigateStatus?.('All Applications')}
            ariaLabel="View all candidate applications"
          />
          <KpiCard
            label="Shortlisted"
            value={summary.shortlisted_count}
            meta={`${summary.waitlisted_count} waitlisted · ${summary.rejected_count} rejected`}
            icon="check"
            onClick={() => onNavigateStatus?.('Shortlisted')}
            ariaLabel="View shortlisted applications"
          />
          <KpiCard
            label="Manual Review"
            value={summary.manual_review_count}
            meta={`${summary.pending_role_assignments} pending role assignment(s)`}
            icon="clipboard"
            onClick={() => navigate('/manual-review')}
            ariaLabel="Open manual review queue"
          />
          <div
            className="card kpi kpi-clickable"
            role="button"
            tabIndex={0}
            aria-label="Open latest fairness audit on Fairness & compliance"
            onClick={() => navigate('/fairness-audit')}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                navigate('/fairness-audit');
              }
            }}
          >
            <div className="klabel">
              <span>Latest Audit Result</span>
              <Icon name="scale" />
            </div>
            <div
              className="big"
              style={{
                fontSize: typeof fairnessValue === 'number' ? '33px' : '21px',
              }}
            >
              {typeof fairnessValue === 'number' ? `${fairnessValue.toFixed(1)}%` : fairnessValue}
            </div>
            <div className="kpi-foot">
              <div className="meta">
                {fairness?.has_audits
                  ? `${fairness.latest_audit_code} · ${fairness.latest_job_code} cohort · ${fairness.latest_outcome}`
                  : 'Run a job cohort check on Fairness & compliance'}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="dashgrid">
        <ActivityAreaChart activitySeries={summary?.activity_series || []} />
        <ScreeningDonutChart
          distribution={summary?.screening_distribution || []}
          measuredParsing={summary?.measured_parsing}
          baselinePct={summary?.baselines?.parsing_baseline_pct ?? 71}
        />
      </div>

      <div className="dashgrid" style={{ marginTop: '16px' }}>
        <div className="card data-card" style={{ marginTop: 0 }}>
          <div className="cardhead">
            <div>
              <h2>Job openings</h2>
              <div className="subtle">Active criteria versions, thresholds, and application counts</div>
            </div>
            <button
              type="button"
              className="secondary"
              onClick={() => navigate('/jobs')}
            >
              Manage jobs
            </button>
          </div>
          {loading ? (
            <div style={{ padding: '20px', display: 'grid', gap: '10px' }}>
              <Skeleton height={24} />
              <Skeleton height={24} />
              <Skeleton height={24} />
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Job</th>
                    <th>Apps</th>
                    <th>Threshold</th>
                    <th>Criteria</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(summary?.recent_jobs || []).map((job) => (
                    <tr
                      key={job.id}
                      tabIndex={0}
                      style={{ cursor: 'pointer' }}
                      onClick={() => navigate('/jobs')}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          navigate('/jobs');
                        }
                      }}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{job.title}</div>
                        <div className="subtle" style={{ fontSize: '11px' }}>
                          {job.job_code} · {job.department}
                        </div>
                      </td>
                      <td>
                        <b>{job.application_count}</b>
                      </td>
                      <td>{job.screening_threshold}/100</td>
                      <td>
                        <span className="version-pill">v{job.current_version}</span>
                      </td>
                      <td>
                        <span className={`status ${job.status}`}>
                          {job.status === 'active' ? 'Active' : 'Closed'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <DepartmentJobsChart departments={summary?.jobs_by_department || []} />
      </div>

      <div className="card data-card">
        <div className="cardhead">
          <div>
            <h2>Recent applications</h2>
            <div className="subtle">Latest submissions across openings · click a row to inspect profile</div>
          </div>
          <button
            type="button"
            className="secondary"
            onClick={() => navigate('/candidates')}
          >
            View all
          </button>
        </div>
        {loading ? (
          <div style={{ padding: '20px', display: 'grid', gap: '10px' }}>
            <Skeleton height={26} />
            <Skeleton height={26} />
          </div>
        ) : (
          <CandidateTable
            candidates={summary?.recent_applications || []}
            onSelectCandidate={(c) => navigate(`/candidates/${c.id}`)}
          />
        )}
      </div>
    </>
  );
}
