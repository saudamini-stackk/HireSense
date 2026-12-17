import { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';
import CandidateTable from '../CandidateTable';
import Icon from '../Icon';
import Badge from '../ui/Badge';
import Drawer from '../ui/Drawer';
import EmptyState from '../ui/EmptyState';
import { Skeleton } from '../ui/Skeleton';
import { formatLocalDateTime } from '../../utils/dateTime';

const formatDateTime = (isoString) => formatLocalDateTime(isoString);

export default function JobDetailDrawer({
  job,
  open,
  onClose,
  onEditJob,
  onConfigureCriteria,
  onRequestToggleStatus,
  onSelectCandidate,
}) {
  const [activeTab, setActiveTab] = useState('overview');
  const [candidatesState, setCandidatesState] = useState({
    loading: false,
    items: [],
    error: '',
  });

  useEffect(() => {
    if (!open || !job) return;
    setActiveTab('overview');
  }, [open, job?.id]);

  useEffect(() => {
    if (!open || !job || activeTab !== 'candidates') return;
    let cancelled = false;
    setCandidatesState({ loading: true, items: [], error: '' });
    apiRequest(`/api/jobs/${job.id}/candidates`)
      .then((res) => {
        if (!cancelled) {
          setCandidatesState({ loading: false, items: res.candidates || [], error: '' });
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setCandidatesState({
            loading: false,
            items: [],
            error: err.message || 'Unable to load candidates.',
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, job, activeTab]);

  if (!job) return null;

  const activeCriteria = job.active_criteria;
  const isClosed = job.status === 'closed';

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={job.title}
      subtitle={`${job.job_code} · ${job.department} · ${job.location} (${
        job.remote_eligible ? 'Remote eligible' : 'On-site'
      })`}
      badge={
        <div style={{ display: 'flex', gap: '6px', marginBottom: '6px' }}>
          <span className={`status ${job.status}`}>
            {isClosed ? 'Closed' : 'Active'}
          </span>
          <span className="version-pill">Criteria v{job.current_version}</span>
        </div>
      }
      footer={
        <>
          <button
            type="button"
            className={isClosed ? 'secondary' : 'danger-soft'}
            onClick={() => onRequestToggleStatus(job)}
          >
            <Icon name={isClosed ? 'reopen' : 'archive'} />
            {isClosed ? 'Reopen job' : 'Close job'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => onConfigureCriteria(job)}
          >
            <Icon name="sliders" /> Configure criteria
          </button>
          <button type="button" className="primary" onClick={() => onEditJob(job)}>
            <Icon name="edit" /> Edit job
          </button>
        </>
      }
    >
      <div className="tabbar" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'overview'}
          className={`tab${activeTab === 'overview' ? ' active' : ''}`}
          onClick={() => setActiveTab('overview')}
        >
          Overview
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'history'}
          className={`tab${activeTab === 'history' ? ' active' : ''}`}
          onClick={() => setActiveTab('history')}
        >
          Criteria history ({job.criteria_versions.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'candidates'}
          className={`tab${activeTab === 'candidates' ? ' active' : ''}`}
          onClick={() => setActiveTab('candidates')}
        >
          Candidates
        </button>
      </div>

      {activeTab === 'overview' && (
        <>
          <div className="card" style={{ padding: '16px' }}>
            <h3 style={{ margin: '0 0 8px', fontSize: '14px' }}>Role description</h3>
            <p className="muted-note" style={{ margin: 0 }}>
              {job.description}
            </p>
            <div
              className="subtle"
              style={{
                marginTop: '14px',
                paddingTop: '12px',
                borderTop: '1px solid var(--line-soft)',
                display: 'flex',
                flexWrap: 'wrap',
                gap: '14px',
              }}
            >
              <span>Created: {formatDateTime(job.created_at)}</span>
              <span>Modified: {formatDateTime(job.updated_at)}</span>
            </div>
          </div>

          {activeCriteria && (
            <div className="card" style={{ padding: '16px' }}>
              <div className="cardhead" style={{ marginBottom: '12px' }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: '14px' }}>
                    Active screening criteria (v{activeCriteria.version_number})
                  </h3>
                  <div className="subtle">
                    Passing threshold: <b>{activeCriteria.screening_threshold}/100</b>
                  </div>
                </div>
                <Badge variant="live">Traceable</Badge>
              </div>

              <div style={{ marginBottom: '14px' }}>
                <div className="subtle" style={{ marginBottom: '6px' }}>
                  Mandatory skills
                </div>
                <div className="skill-tags">
                  {activeCriteria.mandatory_skills.map((skill) => (
                    <span className="tag-chip" key={skill}>
                      {skill}
                    </span>
                  ))}
                </div>
              </div>

              <div>
                <div className="subtle" style={{ marginBottom: '6px' }}>
                  Experience bands &amp; scores
                </div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Band</th>
                        <th>Years</th>
                        <th>Score</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activeCriteria.experience_bands.map((band, idx) => (
                        <tr key={idx}>
                          <td>{band.label}</td>
                          <td>
                            {band.max_years === null || band.max_years === undefined
                              ? `${band.min_years}+ yrs (inclusive)`
                              : `[${band.min_years}, ${band.max_years}) yrs (${band.min_years} incl. to ${band.max_years} excl.)`}
                          </td>
                          <td>
                            <b>{band.score}/100</b>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {activeTab === 'history' && (
        <div className="timeline">
          {job.criteria_versions.map((ver, index) => (
            <div
              key={ver.id}
              className={`timeline-item${index === 0 ? ' latest' : ''}`}
            >
              <div className="cardhead" style={{ marginBottom: '8px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span className="version-pill">v{ver.version_number}</span>
                  {index === 0 && <Badge variant="live">Active</Badge>}
                </div>
                <span className="subtle">{formatDateTime(ver.created_at)}</span>
              </div>
              <div style={{ fontSize: '13px', fontWeight: 550, marginBottom: '8px' }}>
                {ver.change_note || 'Criteria snapshot saved'}
              </div>
              <div className="subtle" style={{ marginBottom: '10px' }}>
                Threshold: <b>{ver.screening_threshold}/100</b> · Location:{' '}
                <b>
                  {ver.job_location
                    ? `${ver.job_location} (${ver.remote_eligible ? 'Remote' : 'On-site'})`
                    : 'Not captured in legacy snapshot'}
                </b>{' '}
                · Author: {ver.created_by}
              </div>
              <div className="skill-tags" style={{ marginBottom: '10px' }}>
                {ver.mandatory_skills.map((skill) => (
                  <span className="tag-chip" key={skill}>
                    {skill}
                  </span>
                ))}
              </div>
              <div className="subtle">
                Bands:{' '}
                {ver.experience_bands
                  .map(
                    (b) =>
                      `${b.label} (${b.min_years}${
                        b.max_years === null || b.max_years === undefined
                          ? '+'
                          : `–${b.max_years}`
                      }y → ${b.score} pts)`
                  )
                  .join(' · ')}
              </div>
            </div>
          ))}
        </div>
      )}

      {activeTab === 'candidates' && (
        <div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: '12px',
            }}
          >
            <div className="subtle">
              Applications linked to {job.title}
            </div>
            <Badge variant="live">Live DB</Badge>
          </div>

          {candidatesState.loading ? (
            <div style={{ display: 'grid', gap: '10px' }}>
              <Skeleton height={34} />
              <Skeleton height={34} />
            </div>
          ) : candidatesState.error ? (
            <EmptyState
              icon="alert"
              title="Unable to load candidates"
              description={candidatesState.error}
            />
          ) : candidatesState.items.length === 0 ? (
            <EmptyState
              icon="users"
              title="No applications submitted yet"
              description="Upload a resume for this job on the Applications page to see screened candidates here."
            />
          ) : (
            <div className="card data-card" style={{ marginTop: 0 }}>
              <CandidateTable
                candidates={candidatesState.items}
                onSelectCandidate={onSelectCandidate}
              />
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
}
