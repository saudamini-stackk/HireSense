/**
 * Audit Trail traceability page.
 * Displays searchable, date-filtered, paginated event logs (20 per page) with investigation/audit links
 * and full filtered CSV export.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { apiDownloadBlob, apiRequest } from '../api/client';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Button from '../components/ui/Button';
import CustomDatePicker from '../components/ui/CustomDatePicker';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import Pagination from '../components/ui/Pagination';
import { Skeleton } from '../components/ui/Skeleton';
import {
  formatLocalDateTime,
  localDateEndToUtcIso,
  localDateStartToUtcIso,
} from '../utils/dateTime';

const EVENT_OPTIONS = [
  { value: 'all', label: 'All events' },
  { value: 'resume_uploaded', label: 'Resume uploaded', group: 'Resume Intake' },
  { value: 'smart_intake_uploaded', label: 'Smart intake upload', group: 'Resume Intake' },
  { value: 'explicit_role_detected', label: 'Explicit role match', group: 'Resume Intake' },
  { value: 'suggested_role_matched', label: 'Suggested role', group: 'Resume Intake' },
  { value: 'manual_job_assignment', label: 'Manual assignment', group: 'Resume Intake' },
  { value: 'assignment_corrected', label: 'Assignment corrected', group: 'Resume Intake' },
  { value: 'duplicate_blocked', label: 'Duplicate blocked', group: 'Resume Intake' },
  { value: 'parsing_failed', label: 'Parsing failed', group: 'Screening' },
  { value: 'parsing_low_confidence', label: 'Low confidence', group: 'Screening' },
  { value: 'screening_completed', label: 'Screening completed', group: 'Screening' },
  { value: 'manual_correction', label: 'Manual correction', group: 'Screening' },
  { value: 'rescreened', label: 'Rescreened', group: 'Screening' },
  { value: 'criteria_version_created', label: 'Criteria updated', group: 'Screening' },
  { value: 'audit_executed', label: 'Manual audit run', group: 'Fairness Audits' },
  { value: 'audit_result', label: 'Audit result', group: 'Fairness Audits' },
  { value: 'fairness_breach_detected', label: 'Fairness breach', group: 'Fairness Audits' },
  { value: 'audit_metadata_updated', label: 'Audit metadata', group: 'Fairness Audits' },
  { value: 'audit_dimension_created', label: 'Dimension configured', group: 'Fairness Audits' },
  { value: 'investigation_created', label: 'Investigation opened', group: 'Investigations' },
  { value: 'reviewer_notes_added', label: 'Reviewer notes', group: 'Investigations' },
  { value: 'corrective_action_logged', label: 'Corrective action', group: 'Investigations' },
  { value: 'investigation_resolved', label: 'Investigation resolved', group: 'Investigations' },
  { value: 'scheduled_audit_executed', label: 'Scheduled audit run', group: 'Maintenance' },
  { value: 'schedule_updated', label: 'Schedule updated', group: 'Maintenance' },
  { value: 'scheduler_failed', label: 'Scheduler failure', group: 'Maintenance' },
  { value: 'quality_tests_executed', label: 'Quality test run', group: 'Maintenance' },
];

const EVENT_LABELS = EVENT_OPTIONS.reduce((acc, opt) => {
  acc[opt.value] = opt.label;
  return acc;
}, {});

function decisionClass(decision) {
  if (decision === 'Shortlisted' || decision === 'Pass' || decision === 'Resolved' || decision === 'Passed') {
    return 'short';
  }
  if (decision === 'Waitlisted' || decision === 'Under Investigation') return 'wait';
  if (
    decision === 'Rejected' ||
    decision === 'Breach Detected' ||
    decision === 'Breach' ||
    decision === 'Open' ||
    decision === 'Failed'
  ) {
    return 'reject';
  }
  if (decision === 'Manual review') return 'review';
  return '';
}

export default function AuditTrailPage({ onToast }) {
  const [data, setData] = useState({ events: [], total: 0, total_all: 0, page: 1, total_pages: 1 });
  const [jobs, setJobs] = useState([]);
  const [search, setSearch] = useState('');
  const [eventType, setEventType] = useState('all');
  const [jobId, setJobId] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);
  const [expandedId, setExpandedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    apiRequest('/api/jobs')
      .then((res) => setJobs(res.jobs || []))
      .catch(() => {});
  }, []);

  const hasActiveFilters = Boolean(
    search.trim() || eventType !== 'all' || jobId !== 'all' || dateFrom || dateTo
  );

  const resetFilters = () => {
    setSearch('');
    setEventType('all');
    setJobId('all');
    setDateFrom('');
    setDateTo('');
    setPage(1);
  };

  const buildQuery = useCallback(
    (includePaging = true) => {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      if (eventType !== 'all') params.set('event_type', eventType);
      if (jobId !== 'all') params.set('job_id', jobId);
      const fromUtc = localDateStartToUtcIso(dateFrom);
      const toUtc = localDateEndToUtcIso(dateTo);
      if (fromUtc) params.set('date_from', fromUtc);
      if (toUtc) params.set('date_to', toUtc);
      if (includePaging) {
        params.set('page', String(page));
        params.set('page_size', '20');
      }
      return params.toString();
    },
    [search, eventType, jobId, dateFrom, dateTo, page]
  );

  const loadEvents = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(`/api/audit?${buildQuery(true)}`);
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load audit trail.');
    } finally {
      setLoading(false);
    }
  }, [buildQuery]);

  useEffect(() => {
    const timer = setTimeout(loadEvents, search ? 180 : 0);
    return () => clearTimeout(timer);
  }, [loadEvents, search]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      await apiDownloadBlob(`/api/audit/export?${buildQuery(false)}`, 'hiresense_audit_trail.csv');
      onToast?.(`Exported ${data.total} filtered audit event(s) to CSV.`);
    } catch (err) {
      onToast?.(err.message || 'Failed to export audit trail.', 'error');
    } finally {
      setExporting(false);
    }
  };

  const jobNameMap = useMemo(() => {
    const map = {};
    jobs.forEach((j) => {
      map[String(j.id)] = `${j.job_code} — ${j.title}`;
    });
    return map;
  }, [jobs]);

  return (
    <>
      <PageHeader
        title="Audit trail"
        description="Chronological traceability across resume intake, screening, criteria versions, investigations, and fairness audits."
        actions={
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            {hasActiveFilters && (
              <Button variant="tertiary" onClick={resetFilters}>
                Reset filters
              </Button>
            )}
            <Button
              variant="secondary"
              disabled={exporting || data.total === 0}
              onClick={handleExportCsv}
            >
              <Icon name="download" /> {exporting ? 'Exporting...' : 'Export CSV'}
            </Button>
          </div>
        }
      />

      <div className="card">
        <div className="toolbar">
          <div className="search-wrap">
            <Icon name="search" />
            <input
              className="query"
              placeholder="Search AUD-/INV-/APP-/HS-, actor or description..."
              aria-label="Search audit trail"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <div className="toolbar-controls">
            <CustomSelect
              ariaLabel="Filter by event type"
              searchable
              searchPlaceholder="Filter event types or groups..."
              value={eventType}
              onChange={(val) => {
                setEventType(val);
                setPage(1);
              }}
              options={EVENT_OPTIONS}
            />

            <CustomSelect
              ariaLabel="Filter by job opening"
              value={jobId}
              onChange={(val) => {
                setJobId(val);
                setPage(1);
              }}
              options={[
                { value: 'all', label: 'All job openings' },
                ...jobs.map((job) => ({
                  value: String(job.id),
                  label: `${job.job_code} — ${job.title}`,
                })),
              ]}
            />

            <CustomDatePicker
              ariaLabel="Audit start date"
              placeholder="From date"
              value={dateFrom}
              max={dateTo || undefined}
              onChange={(val) => {
                setDateFrom(val);
                setPage(1);
              }}
            />
            <CustomDatePicker
              ariaLabel="Audit end date"
              placeholder="To date"
              value={dateTo}
              min={dateFrom || undefined}
              onChange={(val) => {
                setDateTo(val);
                setPage(1);
              }}
            />
          </div>
        </div>

        <div className="active-filters-bar">
          <span className="subtle" style={{ fontSize: '12px' }}>
            Showing <b>{data.total}</b> matching event{data.total === 1 ? '' : 's'}
            {typeof data.total_all === 'number' && data.total_all > 0 && hasActiveFilters
              ? ` of ${data.total_all} total`
              : ''}
          </span>

          {hasActiveFilters && (
            <div className="active-filter-chips">
              {search.trim() && (
                <button
                  type="button"
                  className="filter-chip"
                  onClick={() => {
                    setSearch('');
                    setPage(1);
                  }}
                >
                  Query: &ldquo;{search.trim()}&rdquo; ×
                </button>
              )}
              {eventType !== 'all' && (
                <button
                  type="button"
                  className="filter-chip"
                  onClick={() => {
                    setEventType('all');
                    setPage(1);
                  }}
                >
                  Event: {EVENT_LABELS[eventType] || eventType} ×
                </button>
              )}
              {jobId !== 'all' && (
                <button
                  type="button"
                  className="filter-chip"
                  onClick={() => {
                    setJobId('all');
                    setPage(1);
                  }}
                >
                  Job: {jobNameMap[jobId] || jobId} ×
                </button>
              )}
              {(dateFrom || dateTo) && (
                <button
                  type="button"
                  className="filter-chip"
                  onClick={() => {
                    setDateFrom('');
                    setDateTo('');
                    setPage(1);
                  }}
                >
                  Dates: {dateFrom || 'Any'} → {dateTo || 'Now'} ×
                </button>
              )}
              <Button variant="tertiary" size="sm" onClick={resetFilters}>
                Clear all
              </Button>
            </div>
          )}
        </div>
      </div>

      <div className="card data-card">
        {loading ? (
          <div style={{ padding: '20px', display: 'grid', gap: '10px' }}>
            <Skeleton height={28} />
            <Skeleton height={28} />
            <Skeleton height={28} />
          </div>
        ) : error ? (
          <EmptyState icon="alert" title="Audit trail unavailable" description={error} />
        ) : data.events.length === 0 ? (
          <EmptyState
            icon="search"
            title="No matching audit events"
            description="No audit entries match your current search query, event filter, or local date range."
            action={
              hasActiveFilters ? (
                <Button variant="secondary" onClick={resetFilters}>
                  Reset filters
                </Button>
              ) : null
            }
          />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Event</th>
                    <th>Ref / Job</th>
                    <th>Criteria</th>
                    <th>Outcome</th>
                    <th>Actor</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {data.events.map((ev) => {
                    const isExpanded = expandedId === ev.id;
                    return (
                      <tr
                        key={ev.id}
                        tabIndex={0}
                        style={{ cursor: 'pointer' }}
                        onClick={() => setExpandedId(isExpanded ? null : ev.id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            setExpandedId(isExpanded ? null : ev.id);
                          }
                        }}
                      >
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {formatLocalDateTime(ev.created_at)}
                        </td>
                        <td>
                          <span className="version-pill">
                            {EVENT_LABELS[ev.event_type] || ev.event_type}
                          </span>
                        </td>
                        <td>
                          <b>
                            {ev.candidate_code || ev.audit_code || ev.investigation_code || '—'}
                          </b>
                          <div className="subtle" style={{ fontSize: '11px' }}>
                            {[
                              ev.application_code,
                              ev.job_code,
                              ev.audit_code && ev.candidate_code ? ev.audit_code : null,
                              ev.investigation_code && (ev.candidate_code || ev.audit_code)
                                ? ev.investigation_code
                                : null,
                            ]
                              .filter(Boolean)
                              .join(' · ') || '—'}
                          </div>
                        </td>
                        <td>{ev.criteria_version ? `v${ev.criteria_version}` : '—'}</td>
                        <td>
                          {ev.decision ? (
                            <span className={`status ${decisionClass(ev.decision)}`}>
                              {ev.decision}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{ev.actor}</td>
                        <td className="audit-desc">
                          {isExpanded || ev.description.length <= 115
                            ? ev.description
                            : `${ev.description.slice(0, 115)}…`}
                          {ev.description.length > 115 && (
                            <span
                              style={{
                                marginLeft: '6px',
                                fontSize: '11.5px',
                                color: 'var(--subtle)',
                                fontWeight: 600,
                              }}
                            >
                              {isExpanded ? '(collapse)' : '(read more)'}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <Pagination
              page={data.page}
              pageSize={20}
              total={data.total}
              itemLabel="event"
              onPageChange={setPage}
            />
          </>
        )}
      </div>
    </>
  );
}
