/**
 * Job Openings workspace for creating, editing, closing/reopening vacancies,
 * inspecting criteria version history, and validating non-overlapping experience bands.
 */

import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import Icon from '../components/Icon';
import KpiCard from '../components/KpiCard';
import PageHeader from '../components/PageHeader';
import JobCard from '../components/jobs/JobCard';
import JobDetailDrawer from '../components/jobs/JobDetailDrawer';
import JobFormDrawer from '../components/jobs/JobFormDrawer';
import ConfirmDialog from '../components/ui/ConfirmDialog';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import { CardsSkeletonGrid, KpiSkeletonGrid } from '../components/ui/Skeleton';

export default function JobsPage({ onSelectCandidate, onToast }) {
  const [jobs, setJobs] = useState([]);
  const [summary, setSummary] = useState({
    total: 0,
    active: 0,
    closed: 0,
    total_criteria_versions: 0,
    departments: [],
    locations: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [statusFilter, setStatusFilter] = useState('all');
  const [departmentFilter, setDepartmentFilter] = useState('all');
  const [locationFilter, setLocationFilter] = useState('all');
  const [search, setSearch] = useState('');

  const [detailJob, setDetailJob] = useState(null);
  const [formState, setFormState] = useState({
    open: false,
    mode: 'create',
    job: null,
  });
  const [submitting, setSubmitting] = useState(false);

  const [confirmState, setConfirmState] = useState({
    open: false,
    job: null,
    loading: false,
  });

  const fetchJobs = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams();
      if (statusFilter !== 'all') params.set('status', statusFilter);
      if (departmentFilter !== 'all') params.set('department', departmentFilter);
      if (locationFilter !== 'all') params.set('location', locationFilter);
      if (search.trim()) params.set('search', search.trim());

      const qs = params.toString();
      const data = await apiRequest(`/api/jobs${qs ? `?${qs}` : ''}`);
      setJobs(data.jobs || []);
      setSummary(data.summary);

      if (detailJob) {
        const refreshed = (data.jobs || []).find((j) => j.id === detailJob.id);
        if (refreshed) {
          setDetailJob(refreshed);
        }
      }
    } catch (err) {
      setError(err.message || 'Failed to load job openings.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, departmentFilter, locationFilter, search]);

  useEffect(() => {
    const timer = setTimeout(() => {
      fetchJobs();
    }, search ? 180 : 0);
    return () => clearTimeout(timer);
  }, [fetchJobs, search]);

  const handleOpenCreate = () => {
    setFormState({ open: true, mode: 'create', job: null });
  };

  const handleOpenEdit = (job) => {
    setFormState({ open: true, mode: 'edit', job });
  };

  const handleOpenCriteria = (job) => {
    setFormState({ open: true, mode: 'criteria', job });
  };

  const handleFormSubmit = async (payload) => {
    setSubmitting(true);
    try {
      let savedJob;
      if (formState.mode === 'create') {
        savedJob = await apiRequest('/api/jobs', { method: 'POST', body: payload });
        onToast(`${savedJob.job_code} created with criteria v1.`);
      } else if (formState.mode === 'criteria' && formState.job) {
        savedJob = await apiRequest(`/api/jobs/${formState.job.id}/criteria`, {
          method: 'POST',
          body: payload,
        });
        onToast(`Saved criteria v${savedJob.current_version} for ${savedJob.job_code}.`);
      } else if (formState.job) {
        savedJob = await apiRequest(`/api/jobs/${formState.job.id}`, {
          method: 'PUT',
          body: payload,
        });
        onToast(`Updated ${savedJob.job_code} (criteria v${savedJob.current_version}).`);
      }

      setFormState({ open: false, mode: 'create', job: null });
      if (detailJob && savedJob && detailJob.id === savedJob.id) {
        setDetailJob(savedJob);
      }
      await fetchJobs();
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmToggleStatus = async () => {
    const target = confirmState.job;
    if (!target) return;
    const nextStatus = target.status === 'active' ? 'closed' : 'active';
    setConfirmState((prev) => ({ ...prev, loading: true }));
    try {
      const updated = await apiRequest(`/api/jobs/${target.id}/status`, {
        method: 'PATCH',
        body: { status: nextStatus },
      });
      onToast(
        `${updated.job_code} ${nextStatus === 'closed' ? 'closed' : 'reopened'}.`
      );
      if (detailJob && detailJob.id === updated.id) {
        setDetailJob(updated);
      }
      setConfirmState({ open: false, job: null, loading: false });
      await fetchJobs();
    } catch (err) {
      setConfirmState((prev) => ({ ...prev, loading: false }));
      onToast(err.message || 'Could not update job status.', 'error');
    }
  };

  return (
    <>
      <PageHeader
        title="Job openings"
        description="Manage roles, versioned screening criteria, and active hiring status."
        actions={
          <button type="button" className="primary" onClick={handleOpenCreate}>
            <Icon name="plus" /> New job opening
          </button>
        }
      />

      {loading && summary.total === 0 ? (
        <KpiSkeletonGrid count={4} />
      ) : (
        <div className="kpis stagger-grid">
          <KpiCard
            label="Total openings"
            value={summary.total}
            meta="All configured positions"
            icon="briefcase"
            badge="Live DB"
            badgeVariant="live"
            black
          />
          <KpiCard
            label="Active openings"
            value={summary.active}
            meta="Accepting applications"
            icon="check"
            badge="Live DB"
            badgeVariant="live"
          />
          <KpiCard
            label="Closed openings"
            value={summary.closed}
            meta="Archived from intake"
            icon="archive"
            badge="Live DB"
            badgeVariant="live"
          />
          <KpiCard
            label="Criteria versions"
            value={summary.total_criteria_versions}
            meta="Preserved for audit trail"
            icon="history"
            badge="Live DB"
            badgeVariant="live"
          />
        </div>
      )}

      <div className="card">
        <div className="toolbar">
          <div className="tabbar" role="group" aria-label="Filter by job status">
            {[
              { id: 'all', label: `All (${summary.total})` },
              { id: 'active', label: `Active (${summary.active})` },
              { id: 'closed', label: `Closed (${summary.closed})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                className={`tab${statusFilter === tab.id ? ' active' : ''}`}
                onClick={() => setStatusFilter(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="toolbar-controls">
            <div className="search-wrap">
              <Icon name="search" />
              <input
                className="query"
                placeholder="Search ID, title or skill..."
                aria-label="Search jobs"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>

            <CustomSelect
              ariaLabel="Filter by department"
              value={departmentFilter}
              onChange={(val) => setDepartmentFilter(val)}
              options={[
                { value: 'all', label: 'All departments' },
                ...summary.departments.map((dept) => ({ value: dept, label: dept })),
              ]}
            />

            <CustomSelect
              ariaLabel="Filter by location"
              value={locationFilter}
              onChange={(val) => setLocationFilter(val)}
              options={[
                { value: 'all', label: 'All locations' },
                ...summary.locations.map((loc) => ({ value: loc, label: loc })),
              ]}
            />
          </div>
        </div>
      </div>

      {loading ? (
        <div style={{ marginTop: '16px' }}>
          <CardsSkeletonGrid count={4} />
        </div>
      ) : error ? (
        <div className="card" style={{ marginTop: '16px' }}>
          <EmptyState
            icon="alert"
            title="Unable to load job openings"
            description={error}
            action={
              <button type="button" className="secondary" onClick={fetchJobs}>
                Retry
              </button>
            }
          />
        </div>
      ) : jobs.length === 0 ? (
        <div className="card" style={{ marginTop: '16px' }}>
          <EmptyState
            icon="briefcase"
            title="No matching job openings"
            description="Adjust your search query or filters, or create a new job opening."
            action={
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setStatusFilter('all');
                  setDepartmentFilter('all');
                  setLocationFilter('all');
                  setSearch('');
                }}
              >
                Reset filters
              </button>
            }
          />
        </div>
      ) : (
        <div className="job-grid">
          {jobs.map((job) => (
            <JobCard
              key={job.id}
              job={job}
              onViewDetails={(selected) => setDetailJob(selected)}
              onEditJob={handleOpenEdit}
              onConfigureCriteria={handleOpenCriteria}
              onRequestToggleStatus={(target) =>
                setConfirmState({ open: true, job: target, loading: false })
              }
            />
          ))}
        </div>
      )}

      <JobDetailDrawer
        job={detailJob}
        open={Boolean(detailJob)}
        onClose={() => setDetailJob(null)}
        onEditJob={handleOpenEdit}
        onConfigureCriteria={handleOpenCriteria}
        onRequestToggleStatus={(target) =>
          setConfirmState({ open: true, job: target, loading: false })
        }
        onSelectCandidate={onSelectCandidate}
      />

      <JobFormDrawer
        open={formState.open}
        mode={formState.mode}
        initialJob={formState.job}
        submitting={submitting}
        onClose={() => setFormState({ open: false, mode: 'create', job: null })}
        onSubmit={handleFormSubmit}
      />

      <ConfirmDialog
        open={confirmState.open}
        title={
          confirmState.job?.status === 'active'
            ? `Close ${confirmState.job?.job_code}?`
            : `Reopen ${confirmState.job?.job_code}?`
        }
        message={
          confirmState.job?.status === 'active'
            ? `Closing "${confirmState.job?.title}" marks it inactive while preserving all criteria versions and audit history.`
            : `Reopening "${confirmState.job?.title}" restores it to active recruitment status.`
        }
        confirmLabel={
          confirmState.job?.status === 'active' ? 'Close job' : 'Reopen job'
        }
        confirmVariant={
          confirmState.job?.status === 'active' ? 'danger-soft' : 'primary'
        }
        loading={confirmState.loading}
        onConfirm={handleConfirmToggleStatus}
        onCancel={() =>
          setConfirmState({ open: false, job: null, loading: false })
        }
      />
    </>
  );
}
