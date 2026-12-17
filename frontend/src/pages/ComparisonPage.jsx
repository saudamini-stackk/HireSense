/**
 * Side-by-side candidate comparison view for a single job opening.
 * Explains ranking differences, tie-breaking rules, and criteria version mismatches transparently.
 */

import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiRequest } from '../api/client';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Badge from '../components/ui/Badge';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import { Skeleton } from '../components/ui/Skeleton';

export default function ComparisonPage() {
  const navigate = useNavigate();

  const [jobs, setJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState('');
  const [jobCandidates, setJobCandidates] = useState([]);
  const [appA, setAppA] = useState('');
  const [appB, setAppB] = useState('');

  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    apiRequest('/api/jobs')
      .then((res) => {
        const list = res.jobs || [];
        setJobs(list);
        const preferred = list.find((j) => j.job_code === 'JOB-001') || list[0];
        if (preferred) setSelectedJobId(String(preferred.id));
      })
      .catch((err) => setError(err.message || 'Unable to load job openings.'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedJobId) return;
    let cancelled = false;
    setComparison(null);
    setError('');
    apiRequest(`/api/candidates?job_id=${selectedJobId}&sort_by=rank&sort_dir=asc&page_size=50`)
      .then((res) => {
        if (cancelled) return;
        const items = res.items || [];
        setJobCandidates(items);
        if (items.length >= 2) {
          const hs0412 = items.find((c) => c.candidate_code === 'HS-0412');
          const hs0087 = items.find((c) => c.candidate_code === 'HS-0087');
          setAppA(String((hs0412 || items[0]).id));
          setAppB(String((hs0087 || items[1]).id));
        } else {
          setAppA(items[0] ? String(items[0].id) : '');
          setAppB('');
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Unable to load candidates for job.');
      });
    return () => {
      cancelled = true;
    };
  }, [selectedJobId]);

  useEffect(() => {
    if (!appA || !appB || appA === appB) {
      setComparison(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError('');
    apiRequest(`/api/candidates/compare?app_a=${appA}&app_b=${appB}`)
      .then((res) => {
        if (!cancelled) setComparison(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Unable to compare candidates.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [appA, appB]);

  const renderSideCard = (side) => (
    <div className="card" style={{ display: 'grid', gap: '14px' }}>
      <div className="cardhead">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
            <span className="rank-pill">
              {side.is_ranked ? `Job Rank #${side.rank}` : 'Not Ranked'}
            </span>
            <span className="version-pill">Criteria v{side.criteria_version}</span>
          </div>
          <h2 style={{ margin: 0 }}>{side.name}</h2>
          <div className="subtle">
            {side.candidate_code} · {side.application_code}
          </div>
        </div>
        <span className={`status ${side.status_type}`}>{side.status}</span>
      </div>

      <div>
        <div
          className="big"
          style={{
            fontSize: '36px',
            fontWeight: 700,
            fontVariantNumeric: 'tabular-nums',
            marginBottom: '6px',
          }}
        >
          {side.score === null || side.score === undefined ? '—' : `${side.score}/100`}
        </div>
        <div className="meter">
          <div style={{ width: `${side.score ?? 0}%` }} />
        </div>
        <div className="subtle">
          Threshold: {side.threshold_used ?? '—'}/100 · Band: {side.experience_band_label || 'Not scored'}
        </div>
      </div>

      <div style={{ display: 'grid', gap: '8px', fontSize: '13px' }}>
        <div className="audit-line" style={{ marginTop: 0 }}>
          <span className="subtle">Experience</span>
          <b>
            {side.experience_years === null || side.experience_years === undefined
              ? 'Not extracted'
              : `${side.experience_years} yrs`}
          </b>
        </div>
        <div className="audit-line" style={{ marginTop: 0 }}>
          <span className="subtle">Location</span>
          <b>{side.location || 'Not extracted'}</b>
        </div>
        <div className="audit-line" style={{ marginTop: 0 }}>
          <span className="subtle">Location eligibility</span>
          <b>
            {side.location_matched === null
              ? 'Pending'
              : side.location_matched
              ? 'Location matched'
              : side.remote_eligible_used
              ? 'Remote eligible'
              : 'Mismatch (on-site)'}
          </b>
        </div>
        <div className="audit-line" style={{ marginTop: 0 }}>
          <span className="subtle">Parsing confidence</span>
          <b>{side.parsing_confidence.toFixed(2)}</b>
        </div>
      </div>

      <div>
        <div className="subtle" style={{ marginBottom: '6px' }}>
          Mandatory skills check
        </div>
        <div className="skill-tags">
          {side.matched_skills.map((s) => (
            <span className="tag-chip matched" key={`m-${s}`}>
              {s}
            </span>
          ))}
          {side.missing_skills.map((s) => (
            <span className="tag-chip missing" key={`x-${s}`}>
              Missing: {s}
            </span>
          ))}
        </div>
      </div>

      <p className="muted-note" style={{ margin: 0, fontSize: '12.5px' }}>
        {side.explanation}
      </p>

      <div>
        <button
          type="button"
          className="secondary"
          onClick={() => navigate(`/candidates/${side.application_id}`)}
        >
          Open full profile
        </button>
      </div>
    </div>
  );

  return (
    <>
      <PageHeader
        title="Comparison"
        description="Compare two applicants for the same job opening with ranking explainability."
        actions={<Badge variant="live">Explainable comparison</Badge>}
      />

      <div className="card" style={{ marginBottom: '16px' }}>
        <div className="form-grid-2" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
          <div className="form-field">
            <label htmlFor="cmp-job">Job opening</label>
            <CustomSelect
              id="cmp-job"
              ariaLabel="Job opening"
              fullWidth
              value={selectedJobId}
              onChange={(val) => setSelectedJobId(val)}
              options={jobs.map((job) => ({
                value: String(job.id),
                label: `${job.job_code} — ${job.title}`,
              }))}
            />
          </div>

          <div className="form-field">
            <label htmlFor="cmp-a">Candidate A</label>
            <CustomSelect
              id="cmp-a"
              ariaLabel="Candidate A"
              fullWidth
              searchable={jobCandidates.length >= 6}
              value={appA}
              disabled={jobCandidates.length < 2}
              onChange={(val) => setAppA(val)}
              options={jobCandidates.map((c) => ({
                value: String(c.id),
                label: `${c.candidate_code} · ${c.name}`,
                sublabel: c.score === null ? c.status : `Score ${c.score}/100 · ${c.status}`,
              }))}
            />
          </div>

          <div className="form-field">
            <label htmlFor="cmp-b">Candidate B</label>
            <CustomSelect
              id="cmp-b"
              ariaLabel="Candidate B"
              fullWidth
              searchable={jobCandidates.length >= 6}
              value={appB}
              disabled={jobCandidates.length < 2}
              onChange={(val) => setAppB(val)}
              options={jobCandidates.map((c) => ({
                value: String(c.id),
                label: `${c.candidate_code} · ${c.name}`,
                sublabel: c.score === null ? c.status : `Score ${c.score}/100 · ${c.status}`,
              }))}
            />
          </div>
        </div>
      </div>

      {jobCandidates.length < 2 ? (
        <div className="card">
          <EmptyState
            icon="compare"
            title="Need at least two applicants for this job"
            description="Select a job opening with two or more applications (such as JOB-001 Frontend Developer with HS-0412 and HS-0087), or upload another resume."
          />
        </div>
      ) : appA === appB ? (
        <div className="card">
          <EmptyState
            icon="compare"
            title="Select two different candidates"
            description="Choose distinct candidates in Candidate A and Candidate B to compare."
          />
        </div>
      ) : loading ? (
        <div className="panelgrid">
          <div className="card">
            <Skeleton height={220} />
          </div>
          <div className="card">
            <Skeleton height={220} />
          </div>
        </div>
      ) : error ? (
        <div className="card">
          <EmptyState icon="alert" title="Comparison unavailable" description={error} />
        </div>
      ) : (
        comparison && (
          <div style={{ display: 'grid', gap: '16px' }}>
            <div className="explanation-banner">
              <b>Ranking explanation:</b> {comparison.ranking_explanation}
            </div>

            {comparison.different_criteria_versions && (
              <div className="disclosure-banner" role="note">
                <Icon name="alert" />
                <div>{comparison.version_disclosure}</div>
              </div>
            )}

            <div className="panelgrid">
              {renderSideCard(comparison.candidate_a)}
              {renderSideCard(comparison.candidate_b)}
            </div>
          </div>
        )
      )}
    </>
  );
}
