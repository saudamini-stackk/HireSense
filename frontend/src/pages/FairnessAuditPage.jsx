/**
 * Fairness and Compliance audit dashboard.
 * Computes the 80% selection-rate parity rule within comparable job cohorts, visualises group parity ratios,
 * manages synthetic audit metadata separately from screening, and tracks breach investigations.
 */

import { useCallback, useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import Icon from '../components/Icon';
import KpiCard from '../components/KpiCard';
import PageHeader from '../components/PageHeader';
import {
  GroupSelectionBarChart,
  ParityRatioChart,
  ParityTrendChart,
} from '../components/charts/FairnessCharts';
import Badge from '../components/ui/Badge';
import CustomDatePicker from '../components/ui/CustomDatePicker';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import Pagination from '../components/ui/Pagination';
import { KpiSkeletonGrid, Skeleton } from '../components/ui/Skeleton';
import {
  formatLocalDateTime,
  localDateEndToUtcIso,
  localDateStartToUtcIso,
  parseUtcDate,
} from '../utils/dateTime';

const SUSPECTED_CAUSES = [
  { value: '', label: 'Select suspected cause...' },
  { value: 'screening_criteria', label: 'Screening criteria threshold' },
  { value: 'experience_bands', label: 'Experience band weights' },
  { value: 'mandatory_skills', label: 'Mandatory skill requirements' },
  { value: 'parsing_failures', label: 'Resume parsing failures' },
  { value: 'missing_information', label: 'Missing / incomplete information' },
  { value: 'criteria_history', label: 'Historical criteria changes' },
  { value: 'other', label: 'Other operational factor' },
];

const formatDateTime = (isoString) => formatLocalDateTime(isoString);

function isPassingFollowUpForInvestigation(run, inv) {
  if (!run || run.overall_outcome !== 'Pass' || run.breaches_detected > 0) return false;
  const grp = (run.group_results || []).find((g) => g.group === inv.affected_group);
  return Boolean(grp && grp.status === 'Pass' && grp.parity_ratio !== null && grp.parity_ratio >= 0.8);
}

function getResolutionValidationMessage(inv, draft, runs) {
  if (!draft || draft.status !== 'Resolved') return '';
  const action = (draft.corrective_action || '').trim();
  if (action.length < 12) {
    return 'Document a meaningful corrective action (at least 12 characters) before resolving.';
  }
  if (!draft.follow_up_audit_id) {
    return 'Attach a valid subsequent follow-up audit that passes the 80% threshold before resolving.';
  }
  const followUp = runs.find((r) => String(r.id) === String(draft.follow_up_audit_id));
  if (!followUp) {
    return 'Selected follow-up audit is invalid or unavailable.';
  }
  if (followUp.overall_outcome === 'Insufficient Data') {
    return `Cannot resolve: ${followUp.audit_code} has Insufficient Data and does not confirm fairness parity.`;
  }
  const grp = (followUp.group_results || []).find((g) => g.group === inv.affected_group);
  if (!grp) {
    return `Cannot resolve: ${followUp.audit_code} does not evaluate '${inv.affected_group}'.`;
  }
  if (grp.parity_ratio === null || grp.parity_ratio < 0.8 || grp.status !== 'Pass') {
    const pct = grp.parity_ratio_pct !== null ? `${grp.parity_ratio_pct}%` : 'Undefined';
    return `Cannot resolve: ${followUp.audit_code} still reports '${inv.affected_group}' parity at ${pct}, below the 80.0% threshold.`;
  }
  if (followUp.overall_outcome !== 'Pass' || followUp.breaches_detected > 0) {
    return `Cannot resolve: ${followUp.audit_code} still reports ${followUp.overall_outcome}.`;
  }
  return '';
}

function outcomeStatusClass(outcome) {
  if (outcome === 'Pass') return 'short';
  if (outcome === 'Breach Detected' || outcome === 'Breach') return 'reject';
  if (outcome === 'Insufficient Data') return 'wait';
  return 'review';
}

export default function FairnessAuditPage({ onToast }) {
  const [jobs, setJobs] = useState([]);
  const [overview, setOverview] = useState(null);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [runningAudit, setRunningAudit] = useState(false);

  // Audit filter & execution parameters
  const [selectedJobId, setSelectedJobId] = useState('');
  const [criteriaVersion, setCriteriaVersion] = useState('all');
  const [dimension, setDimension] = useState('university_tier');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [expandedGroup, setExpandedGroup] = useState(null);

  // Investigation editor state keyed by investigation id
  const [invEdits, setInvEdits] = useState({});
  const [savingInvId, setSavingInvId] = useState(null);

  // Synthetic audit metadata & pagination state
  const [showMetadataPanel, setShowMetadataPanel] = useState(false);
  const [candidatesMeta, setCandidatesMeta] = useState([]);
  const [metaSearch, setMetaSearch] = useState('');
  const [metaPage, setMetaPage] = useState(1);
  const [historyPage, setHistoryPage] = useState(1);
  const [newDimKey, setNewDimKey] = useState('');
  const [newDimLabel, setNewDimLabel] = useState('');
  const [newDimGroups, setNewDimGroups] = useState('');

  const loadFairnessData = useCallback(async () => {
    setLoading(true);
    try {
      const [jobsRes, ovRes] = await Promise.all([
        apiRequest('/api/jobs'),
        apiRequest('/api/fairness/overview'),
      ]);
      const jobList = jobsRes.jobs || [];
      setJobs(jobList);
      setOverview(ovRes);
      setSelectedJobId((prev) => prev || (jobList[0] ? String(jobList[0].id) : ''));

      if (ovRes.latest_run) {
        setSelectedRunId((prev) => {
          if (prev && ovRes.runs.some((r) => r.id === prev)) return prev;
          return ovRes.latest_run.id;
        });
      }

      const drafts = {};
      for (const inv of ovRes.investigations || []) {
        drafts[inv.id] = {
          status: inv.status,
          assigned_reviewer: inv.assigned_reviewer || 'Lead Recruiter',
          suspected_cause: inv.suspected_cause || '',
          investigation_notes: inv.investigation_notes || '',
          corrective_action: inv.corrective_action || '',
          follow_up_audit_id: inv.follow_up_audit_id ? String(inv.follow_up_audit_id) : '',
        };
      }
      setInvEdits(drafts);
    } catch (err) {
      onToast?.(err.message || 'Unable to load fairness audit data.', 'error');
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadFairnessData();
  }, [loadFairnessData]);

  const loadCandidatesMeta = async () => {
    try {
      const res = await apiRequest('/api/fairness/candidates-metadata');
      setCandidatesMeta(res.candidates || []);
    } catch (err) {
      onToast?.(err.message || 'Unable to load candidate audit metadata.', 'error');
    }
  };

  useEffect(() => {
    if (showMetadataPanel) {
      loadCandidatesMeta();
    }
  }, [showMetadataPanel]);

  useEffect(() => {
    if (!loading && typeof window !== 'undefined' && window.location.hash === '#investigations') {
      document.getElementById('investigations')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }, [loading]);

  const filteredCandidatesMeta = candidatesMeta.filter((cand) => {
    const q = metaSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      (cand.candidate_code || '').toLowerCase().includes(q) ||
      (cand.full_name || '').toLowerCase().includes(q)
    );
  });

  const pagedCandidatesMeta = filteredCandidatesMeta.slice((metaPage - 1) * 20, metaPage * 20);

  const selectedJob = jobs.find((j) => String(j.id) === String(selectedJobId)) || null;
  const availableVersions = selectedJob?.criteria_versions || [];

  const handleRunAudit = async () => {
    if (!selectedJobId) {
      onToast?.('Select a job opening to audit.', 'error');
      return;
    }
    setRunningAudit(true);
    try {
      const body = {
        job_id: Number(selectedJobId),
        dimension,
        criteria_version: criteriaVersion === 'all' ? null : Number(criteriaVersion),
        date_from: localDateStartToUtcIso(dateFrom),
        date_to: localDateEndToUtcIso(dateTo),
      };
      const created = await apiRequest('/api/fairness/audits/run', {
        method: 'POST',
        body,
      });
      setSelectedRunId(created.id);
      setExpandedGroup(null);
      onToast?.(
        `Audit ${created.audit_code} completed (${created.job_code}): ${created.overall_outcome}.`
      );
      await loadFairnessData();
    } catch (err) {
      onToast?.(err.message || 'Failed to execute fairness audit.', 'error');
    } finally {
      setRunningAudit(false);
    }
  };

  const handleInvestigationSave = async (invId) => {
    const draft = invEdits[invId];
    const inv = investigations.find((item) => item.id === invId);
    if (!draft || !inv) return;

    const validationError = getResolutionValidationMessage(inv, draft, runs);
    if (validationError) {
      onToast?.(validationError, 'error');
      return;
    }

    setSavingInvId(invId);
    try {
      const updated = await apiRequest(`/api/fairness/investigations/${invId}`, {
        method: 'PATCH',
        body: {
          status: draft.status,
          assigned_reviewer: draft.assigned_reviewer,
          suspected_cause: draft.suspected_cause || null,
          investigation_notes: draft.investigation_notes,
          corrective_action: draft.corrective_action,
          follow_up_audit_id: draft.follow_up_audit_id
            ? Number(draft.follow_up_audit_id)
            : null,
        },
      });
      onToast?.(`Saved ${updated.investigation_code} (${updated.status}).`);
      await loadFairnessData();
    } catch (err) {
      onToast?.(err.message || 'Could not update investigation.', 'error');
    } finally {
      setSavingInvId(null);
    }
  };

  const handleAttributeChange = async (candidateId, dimKey, newValue) => {
    try {
      await apiRequest(`/api/fairness/candidates/${candidateId}/audit-attributes`, {
        method: 'PATCH',
        body: { attributes: { [dimKey]: newValue || null } },
      });
      onToast?.('Updated synthetic audit metadata (screening scores untouched).');
      await loadCandidatesMeta();
    } catch (err) {
      onToast?.(err.message || 'Failed to update audit metadata.', 'error');
    }
  };

  const handleAddDimension = async (e) => {
    e.preventDefault();
    try {
      const groups = newDimGroups
        .split(',')
        .map((g) => g.trim())
        .filter(Boolean);
      await apiRequest('/api/fairness/dimensions', {
        method: 'POST',
        body: {
          key: newDimKey,
          label: newDimLabel,
          allowed_groups: groups,
          description: 'Recruiter-configured synthetic audit dimension.',
        },
      });
      setNewDimKey('');
      setNewDimLabel('');
      setNewDimGroups('');
      onToast?.('Added configurable audit dimension.');
      await loadFairnessData();
    } catch (err) {
      onToast?.(err.message || 'Could not create dimension.', 'error');
    }
  };

  const runs = overview?.runs || [];
  const activeRun = runs.find((r) => r.id === selectedRunId) || overview?.latest_run || null;
  const investigations = overview?.investigations || [];
  const schedule = overview?.schedule;
  const dimensions = overview?.dimensions || [];
  const activeDimObj = dimensions.find((d) => d.key === dimension);

  return (
    <>
      <PageHeader
        title="Fairness & compliance"
        description="Evaluate selection-rate parity within comparable job cohorts and manage breach investigations."
        actions={
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="secondary"
              onClick={() => setShowMetadataPanel((prev) => !prev)}
            >
              <Icon name="sliders" />
              {showMetadataPanel ? 'Hide audit metadata' : 'Synthetic audit metadata'}
            </button>
            <button
              type="button"
              className="primary"
              disabled={runningAudit || !selectedJobId}
              onClick={handleRunAudit}
            >
              <Icon name="scale" />
              {runningAudit ? 'Running audit...' : 'Run Audit'}
            </button>
          </div>
        }
      />

      {/* Audit Scope & Filter Toolbar */}
      <div className="card" style={{ marginBottom: '16px', display: 'grid', gap: '12px' }}>
        <div className="form-grid-2" style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}>
          <div className="form-field">
            <label htmlFor="audit-job">Comparable job opening</label>
            <CustomSelect
              id="audit-job"
              ariaLabel="Comparable job opening"
              fullWidth
              value={selectedJobId}
              onChange={(val) => {
                setSelectedJobId(val);
                setCriteriaVersion('all');
              }}
              options={jobs.map((job) => ({
                value: String(job.id),
                label: `${job.job_code} — ${job.title}`,
                sublabel: `${job.application_count} apps`,
              }))}
            />
          </div>

          <div className="form-field">
            <label htmlFor="audit-version">Criteria version</label>
            <CustomSelect
              id="audit-version"
              ariaLabel="Criteria version"
              fullWidth
              value={criteriaVersion}
              onChange={(val) => setCriteriaVersion(val)}
              options={[
                { value: 'all', label: 'All versions in job' },
                ...availableVersions.map((v) => ({
                  value: String(v.version_number),
                  label: `v${v.version_number} (Threshold ${v.screening_threshold}/100)`,
                })),
              ]}
            />
          </div>

          <div className="form-field">
            <label htmlFor="audit-dimension">Audit dimension</label>
            <CustomSelect
              id="audit-dimension"
              ariaLabel="Audit dimension"
              fullWidth
              value={dimension}
              onChange={(val) => setDimension(val)}
              options={dimensions.map((d) => ({
                value: d.key,
                label: d.label,
              }))}
            />
          </div>

          <div className="form-field">
            <label htmlFor="audit-date-from">Date range (optional)</label>
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
              <CustomDatePicker
                id="audit-date-from"
                ariaLabel="Audit start date"
                placeholder="From date"
                value={dateFrom}
                max={dateTo || undefined}
                onChange={(val) => setDateFrom(val)}
              />
              <CustomDatePicker
                ariaLabel="Audit end date"
                placeholder="To date"
                value={dateTo}
                min={dateFrom || undefined}
                onChange={(val) => setDateTo(val)}
              />
            </div>
          </div>
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '12px',
            flexWrap: 'wrap',
            fontSize: '12px',
            color: 'var(--subtle)',
            paddingTop: '8px',
            borderTop: '1px solid var(--line-soft)',
          }}
        >
          <span>
            Last audit: <b>{activeRun ? `${activeRun.audit_code} (${formatDateTime(activeRun.created_at)})` : 'Not Yet Audited'}</b>
          </span>
          <span>
            Scheduled maintenance ({schedule?.frequency || 'weekly'}):{' '}
            <b>
              {schedule?.enabled
                ? schedule?.next_run_at
                  ? `Next ${formatDateTime(schedule.next_run_at)}`
                  : 'Enabled'
                : 'Disabled'}
            </b>
          </span>
        </div>
      </div>

      {/* Collapsible Synthetic Audit Metadata & Dimension Manager */}
      {showMetadataPanel && (
        <div className="card data-card" style={{ marginBottom: '16px', display: 'grid', gap: '14px' }}>
          <div className="cardhead">
            <div>
              <h2>Declared synthetic audit metadata</h2>
              <div className="subtle">
                Stored separately from screening inputs · Editing metadata never alters screening scores or rankings
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Badge variant="baseline">Synthetic only</Badge>
              <button
                type="button"
                className="ghost-btn"
                onClick={() => setShowMetadataPanel(false)}
              >
                Collapse
              </button>
            </div>
          </div>

          <div style={{ padding: '0 18px', display: 'grid', gap: '12px' }}>
            <form
              onSubmit={handleAddDimension}
              style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'end' }}
            >
              <div className="form-field" style={{ minWidth: '140px' }}>
                <label htmlFor="dim-key">Dimension key</label>
                <input
                  id="dim-key"
                  className="field-input"
                  placeholder="e.g. region_group"
                  value={newDimKey}
                  onChange={(e) => setNewDimKey(e.target.value)}
                  required
                />
              </div>
              <div className="form-field" style={{ minWidth: '180px' }}>
                <label htmlFor="dim-label">Display label</label>
                <input
                  id="dim-label"
                  className="field-input"
                  placeholder="e.g. Region Group (Synthetic)"
                  value={newDimLabel}
                  onChange={(e) => setNewDimLabel(e.target.value)}
                  required
                />
              </div>
              <div className="form-field" style={{ flex: 1, minWidth: '220px' }}>
                <label htmlFor="dim-groups">Group labels (comma separated)</label>
                <input
                  id="dim-groups"
                  className="field-input"
                  placeholder="Group A, Group B"
                  value={newDimGroups}
                  onChange={(e) => setNewDimGroups(e.target.value)}
                  required
                />
              </div>
              <button type="submit" className="secondary">
                Add dimension
              </button>
            </form>

            <div className="search-wrap" style={{ maxWidth: '340px' }}>
              <Icon name="search" />
              <input
                className="query"
                placeholder="Search candidate code or name..."
                value={metaSearch}
                onChange={(e) => {
                  setMetaSearch(e.target.value);
                  setMetaPage(1);
                }}
              />
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Candidate</th>
                  <th>Name</th>
                  <th>{activeDimObj?.label || dimension}</th>
                </tr>
              </thead>
              <tbody>
                {pagedCandidatesMeta.map((cand) => (
                  <tr key={cand.id}>
                    <td>
                      <b>{cand.candidate_code}</b>
                    </td>
                    <td>{cand.full_name}</td>
                    <td>
                      <CustomSelect
                        size="sm"
                        ariaLabel={`Audit group for ${cand.candidate_code}`}
                        value={cand.audit_attributes?.[dimension] || ''}
                        onChange={(val) => handleAttributeChange(cand.id, dimension, val)}
                        options={[
                          { value: '', label: 'Undeclared / Missing' },
                          ...(activeDimObj?.allowed_groups || []).map((grp) => ({
                            value: grp,
                            label: grp,
                          })),
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={metaPage}
            pageSize={20}
            total={filteredCandidatesMeta.length}
            itemLabel="candidate"
            onPageChange={setMetaPage}
          />
        </div>
      )}

      {loading ? (
        <KpiSkeletonGrid count={4} />
      ) : !activeRun ? (
        <div className="kpis stagger-grid">
          <KpiCard
            label="Overall audit outcome"
            value="Not Yet Audited"
            meta="Select a job opening and click Run Audit"
            icon="scale"
            black
          />
          <KpiCard
            label="Groups evaluated"
            value="—"
            meta="Mandatory parity threshold: 80%"
            icon="users"
          />
          <KpiCard
            label="Lowest parity ratio"
            value="—"
            meta="Computed at full floating-point precision"
            icon="shield"
          />
          <KpiCard
            label="Detected breaches"
            value={0}
            meta="Open investigations: 0"
            icon="clipboard"
          />
        </div>
      ) : (
        <>
          <div className="kpis stagger-grid">
            <KpiCard
              label="Overall audit outcome"
              value={activeRun.overall_outcome}
              meta={`${activeRun.audit_code} · ${activeRun.job_code} (${activeRun.dimension_label})`}
              icon="scale"
              badge={activeRun.trigger_type}
              badgeVariant={
                activeRun.overall_outcome === 'Pass'
                  ? 'live'
                  : activeRun.overall_outcome === 'Breach Detected'
                  ? 'preview'
                  : 'baseline'
              }
              black
            />
            <KpiCard
              label="Lowest parity ratio"
              value={
                activeRun.lowest_parity_pct !== null ? activeRun.lowest_parity_pct : 'Undefined'
              }
              suffix={activeRun.lowest_parity_pct !== null ? '%' : ''}
              meta="80.0% minimum parity threshold"
              icon="shield"
            />
            <KpiCard
              label="Groups / Breaches"
              value={activeRun.groups_evaluated}
              meta={`${activeRun.breaches_detected} breach(es) detected`}
              icon="users"
            />
            <KpiCard
              label="Applications evaluated"
              value={activeRun.applications_included}
              meta={`${activeRun.applications_excluded} excluded (manual/pending/undeclared)`}
              icon="file"
            />
          </div>

          {/* Warnings & Denominator Policy */}
          <div style={{ display: 'grid', gap: '10px', marginBottom: '16px' }}>
            {activeRun.mixed_criteria_versions && (
              <div className="disclosure-banner">
                <Icon name="alert" />
                <div>
                  <b>Mixed criteria versions:</b> This audit spans multiple criteria versions within{' '}
                  {activeRun.job_code}. Filter by a specific criteria version for strict cohort comparability.
                </div>
              </div>
            )}

            {activeRun.small_sample_warning && (
              <div className="disclosure-banner">
                <Icon name="alert" />
                <div>
                  <b>Insufficient-data / small-sample warning:</b> One or more groups contain fewer than
                  5 completed applications. Valid calculated breaches are still flagged and require review.
                </div>
              </div>
            )}

            <div className="policy-note">
              <b>Denominator &amp; Exclusion Policy:</b> {activeRun.denominator_policy}{' '}
              <span>
                (Excluded in {activeRun.audit_code}:{' '}
                {activeRun.exclusion_breakdown?.manual_review ?? 0} manual review,{' '}
                {activeRun.exclusion_breakdown?.pending_role_assignment ?? 0} pending role assignment,{' '}
                {activeRun.exclusion_breakdown?.undeclared_group ?? 0} undeclared audit group.)
              </span>{' '}
              <em>
                Note: Passing the 80% rule is supporting parity evidence and does not prove the absence of discrimination.
              </em>
            </div>
          </div>

          <div className="dashgrid">
            <GroupSelectionBarChart groupResults={activeRun.group_results} />
            <ParityRatioChart groupResults={activeRun.group_results} />
          </div>

          <div style={{ marginTop: '16px' }}>
            <ParityTrendChart
              runs={runs.filter(
                (r) => r.job_id === activeRun.job_id && r.dimension === activeRun.dimension
              )}
            />
          </div>

          {/* Group-wise Calculation Breakdown */}
          <div className="card data-card">
            <div className="cardhead">
              <div>
                <h2>Group-wise fairness results · {activeRun.audit_code}</h2>
                <div className="subtle">
                  Full precision used for pass/breach classification; click Inspect to view exact calculation
                </div>
              </div>
              <span className={`status ${outcomeStatusClass(activeRun.overall_outcome)}`}>
                {activeRun.overall_outcome}
              </span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Audit Group</th>
                    <th>Shortlisted / Eligible</th>
                    <th>Selection Rate</th>
                    <th>Parity Ratio</th>
                    <th>Status</th>
                    <th>Calculation</th>
                  </tr>
                </thead>
                <tbody>
                  {activeRun.group_results.map((g) => (
                    <tr key={g.group}>
                      <td>
                        <b>{g.group}</b>
                        {g.small_sample_warning && (
                          <div className="subtle" style={{ fontSize: '11px' }}>
                            Small sample (n={g.eligible_count} &lt; 5)
                          </div>
                        )}
                      </td>
                      <td>
                        {g.shortlisted_count} / {g.eligible_count}
                      </td>
                      <td>{g.selection_rate_pct}%</td>
                      <td>
                        {g.parity_ratio_pct !== null ? `${g.parity_ratio_pct}%` : 'Undefined'}
                      </td>
                      <td>
                        <span className={`status ${outcomeStatusClass(g.status)}`}>
                          {g.status}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          className="ghost-btn"
                          onClick={() =>
                            setExpandedGroup((prev) => (prev === g.group ? null : g.group))
                          }
                        >
                          {expandedGroup === g.group ? 'Hide formula' : 'Inspect'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {expandedGroup && (
              <div style={{ padding: '14px 18px', borderTop: '1px solid var(--line-soft)' }}>
                <div className="calc-formula">
                  {activeRun.group_results.find((x) => x.group === expandedGroup)?.formula}
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {/* Breach Investigation & Corrective Action Workflow */}
      <div id="investigations" className="card" style={{ marginTop: '16px', display: 'grid', gap: '14px' }}>
        <div className="cardhead">
          <div>
            <h2>Breach investigations &amp; corrective actions</h2>
            <div className="subtle">
              Resolving a breach requires a documented corrective action and a subsequent follow-up audit
            </div>
          </div>
          <Badge variant={overview?.open_investigations_count > 0 ? 'preview' : 'live'}>
            {overview?.open_investigations_count || 0} open
          </Badge>
        </div>

        {investigations.length === 0 ? (
          <EmptyState
            icon="check"
            title="No breach investigations recorded"
            description="When an audit run detects a parity ratio below 0.80, a persistent investigation record is opened here."
          />
        ) : (
          <div style={{ display: 'grid', gap: '12px' }}>
            {investigations.map((inv) => {
              const draft = invEdits[inv.id] || {};
              const eligibleFollowUps = runs.filter((r) => {
                if (r.job_id !== inv.job_id || r.dimension !== inv.dimension || r.id === inv.audit_run_id) {
                  return false;
                }
                const runDt = parseUtcDate(r.created_at);
                const invDt = parseUtcDate(inv.created_at);
                return runDt && invDt && runDt >= invDt;
              });
              const resolutionError = getResolutionValidationMessage(inv, draft, runs);

              return (
                <div
                  key={inv.id}
                  className={`investigation-card${inv.status !== 'Resolved' ? ' open-breach' : ''}`}
                >
                  <div className="cardhead">
                    <div>
                      <div className="job-code">
                        {inv.investigation_code} · {inv.job_code} ({inv.job_title}) · Detected{' '}
                        {formatDateTime(inv.created_at)}
                      </div>
                      <h3 style={{ margin: '4px 0 0', fontSize: '15.5px' }}>
                        Affected group: {inv.affected_group} ({inv.detected_parity_pct}% parity)
                      </h3>
                    </div>
                    <span
                      className={`status ${
                        inv.status === 'Resolved'
                          ? 'short'
                          : inv.status === 'Under Investigation'
                          ? 'wait'
                          : 'reject'
                      }`}
                    >
                      {inv.status}
                    </span>
                  </div>

                  <div className="form-grid-2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                    <div className="form-field">
                      <label>Status</label>
                      <CustomSelect
                        ariaLabel={`Investigation status for ${inv.investigation_code}`}
                        fullWidth
                        value={draft.status || inv.status}
                        onChange={(val) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], status: val },
                          }))
                        }
                        options={[
                          { value: 'Open', label: 'Open' },
                          { value: 'Under Investigation', label: 'Under Investigation' },
                          { value: 'Resolved', label: 'Resolved' },
                        ]}
                      />
                    </div>

                    <div className="form-field">
                      <label>Assigned reviewer</label>
                      <input
                        className="field-input"
                        value={draft.assigned_reviewer || ''}
                        onChange={(e) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], assigned_reviewer: e.target.value },
                          }))
                        }
                      />
                    </div>

                    <div className="form-field">
                      <label>Suspected cause</label>
                      <CustomSelect
                        ariaLabel={`Suspected cause for ${inv.investigation_code}`}
                        fullWidth
                        value={draft.suspected_cause || ''}
                        onChange={(val) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], suspected_cause: val },
                          }))
                        }
                        options={SUSPECTED_CAUSES}
                      />
                    </div>
                  </div>

                  <div className="form-grid-2">
                    <div className="form-field">
                      <label>Investigation notes</label>
                      <textarea
                        className="field-textarea"
                        style={{ minHeight: '64px' }}
                        placeholder="Document review findings across criteria, skills, or parsing..."
                        value={draft.investigation_notes || ''}
                        onChange={(e) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], investigation_notes: e.target.value },
                          }))
                        }
                      />
                    </div>

                    <div className="form-field">
                      <label>Corrective action (required before resolution)</label>
                      <textarea
                        className="field-textarea"
                        style={{ minHeight: '64px' }}
                        placeholder="Record structural criteria or workflow action taken..."
                        value={draft.corrective_action || ''}
                        onChange={(e) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], corrective_action: e.target.value },
                          }))
                        }
                      />
                    </div>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'end',
                      gap: '12px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <div className="form-field" style={{ minWidth: '280px', flex: 1 }}>
                      <label>Follow-up audit (required for resolution)</label>
                      <CustomSelect
                        ariaLabel={`Follow-up audit for ${inv.investigation_code}`}
                        fullWidth
                        value={draft.follow_up_audit_id || ''}
                        onChange={(val) =>
                          setInvEdits((prev) => ({
                            ...prev,
                            [inv.id]: { ...prev[inv.id], follow_up_audit_id: val },
                          }))
                        }
                        options={[
                          { value: '', label: 'No follow-up audit linked yet' },
                          ...eligibleFollowUps.map((r) => {
                            const passes = isPassingFollowUpForInvestigation(r, inv);
                            return {
                              value: String(r.id),
                              label: `${r.audit_code} · ${r.overall_outcome} (${
                                r.lowest_parity_pct !== null ? `${r.lowest_parity_pct}%` : 'Undefined'
                              })`,
                              sublabel: passes
                                ? 'Meets 80% threshold — eligible for resolution'
                                : 'Does not pass 80% threshold — cannot resolve',
                            };
                          }),
                        ]}
                      />
                    </div>

                    <button
                      type="button"
                      className="primary"
                      disabled={savingInvId === inv.id}
                      onClick={() => handleInvestigationSave(inv.id)}
                    >
                      {savingInvId === inv.id ? 'Saving...' : 'Save investigation'}
                    </button>
                  </div>

                  {resolutionError && (
                    <div
                      className="policy-note"
                      role="alert"
                      style={{
                        borderColor: '#e4c6c2',
                        background: '#fdf4f3',
                        color: '#8f2f2f',
                      }}
                    >
                      <b>Resolution blocked:</b> {resolutionError}
                    </div>
                  )}

                  {inv.resolution_history?.length > 0 && (
                    <div className="subtle" style={{ fontSize: '11.5px', borderTop: '1px solid var(--line-soft)', paddingTop: '8px' }}>
                      History:{' '}
                      {inv.resolution_history
                        .map((h) => `[${h.status}] ${h.note}`)
                        .join(' · ')}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Historical Audit Snapshots */}
      {runs.length > 0 && (
        <div className="card data-card">
          <div className="cardhead">
            <div>
              <h2>Historical audit records</h2>
              <div className="subtle">Immutable audit snapshots · select a row to inspect</div>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Audit ID</th>
                  <th>Job</th>
                  <th>Dimension</th>
                  <th>Trigger</th>
                  <th>Included / Excluded</th>
                  <th>Lowest Parity</th>
                  <th>Outcome</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {runs.slice((historyPage - 1) * 20, historyPage * 20).map((r) => (
                  <tr
                    key={r.id}
                    tabIndex={0}
                    style={{
                      cursor: 'pointer',
                      background: activeRun?.id === r.id ? '#f2efe8' : undefined,
                    }}
                    onClick={() => {
                      setSelectedRunId(r.id);
                      setExpandedGroup(null);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setSelectedRunId(r.id);
                      }
                    }}
                  >
                    <td>
                      <b>{r.audit_code}</b>
                    </td>
                    <td>
                      {r.job_code} · {r.job_title}
                      {r.criteria_version ? ` (v${r.criteria_version})` : ''}
                    </td>
                    <td>{r.dimension_label}</td>
                    <td>
                      <span className="version-pill">
                        {r.trigger_type === 'scheduled' ? 'Scheduled' : 'Manual'}
                      </span>
                    </td>
                    <td>
                      {r.applications_included} / {r.applications_excluded}
                    </td>
                    <td>
                      {r.lowest_parity_pct !== null ? `${Number(r.lowest_parity_pct).toFixed(1)}%` : 'Undefined'}
                    </td>
                    <td>
                      <span className={`status ${outcomeStatusClass(r.overall_outcome)}`}>
                        {r.overall_outcome}
                      </span>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>{formatDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={historyPage}
            pageSize={20}
            total={runs.length}
            itemLabel="audit run"
            onPageChange={setHistoryPage}
          />
        </div>
      )}
    </>
  );
}
