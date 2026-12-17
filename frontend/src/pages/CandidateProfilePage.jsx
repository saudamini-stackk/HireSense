/**
 * Detailed applicant profile page displaying extracted resume fields, screening explanations,
 * criteria version used, immutable screening history, and secure resume download.
 */

import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { apiDownloadBlob, apiRequest } from '../api/client';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Badge from '../components/ui/Badge';
import EmptyState from '../components/ui/EmptyState';
import { KpiSkeletonGrid, Skeleton } from '../components/ui/Skeleton';
import { formatLocalDateTime } from '../utils/dateTime';

const formatDateTime = (isoString) => formatLocalDateTime(isoString);

export default function CandidateProfilePage({ onToast }) {
  const { id } = useParams();
  const navigate = useNavigate();

  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    apiRequest(`/api/candidates/${id}`)
      .then((res) => {
        if (!cancelled) {
          setProfile(res);
          setError('');
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || 'Unable to load candidate profile.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [id]);

  const handleDownloadOriginal = async () => {
    if (!profile) return;
    setDownloading(true);
    try {
      await apiDownloadBlob(
        `/api/applications/${profile.id}/file`,
        profile.resume.original_filename
      );
    } catch (err) {
      onToast?.(err.message || 'Could not download resume file.', 'error');
    } finally {
      setDownloading(false);
    }
  };

  if (loading) {
    return (
      <>
        <PageHeader title="Candidate profile" description="Loading screening traceability..." />
        <KpiSkeletonGrid count={3} />
        <div className="card">
          <Skeleton height={180} />
        </div>
      </>
    );
  }

  if (error || !profile) {
    return (
      <>
        <PageHeader
          title="Candidate profile"
          description="Application record unavailable"
          actions={
            <button type="button" className="secondary" onClick={() => navigate('/candidates')}>
              <Icon name="arrowLeft" /> Back to candidates
            </button>
          }
        />
        <div className="card">
          <EmptyState icon="alert" title="Profile not found" description={error} />
        </div>
      </>
    );
  }

  const {
    candidate,
    job,
    resume,
    screening,
    screening_history,
    manual_reviews,
    submitted_details,
    other_applications,
  } = profile;

  const rankMetaText = screening.is_ranked
    ? `Job Rank #${screening.rank} of ${screening.total_ranked_in_job} ranked in ${job.job_code}`
    : `Not Ranked in ${job.job_code}`;

  return (
    <>
      <PageHeader
        title={candidate.full_name}
        description={`${candidate.candidate_code} · ${profile.application_code} · Applied for ${job.title} (${job.job_code})`}
        actions={
          <>
            <button type="button" className="secondary" onClick={() => navigate('/candidates')}>
              <Icon name="arrowLeft" /> Candidates
            </button>
            <button
              type="button"
              className="secondary"
              disabled={downloading}
              onClick={handleDownloadOriginal}
            >
              <Icon name="download" />
              {downloading ? 'Downloading...' : 'Download resume'}
            </button>
            {screening.status === 'Manual review' && (
              <button
                type="button"
                className="primary"
                onClick={() => navigate('/manual-review')}
              >
                <Icon name="clipboard" /> Review &amp; rescreen
              </button>
            )}
          </>
        }
      />

      <div className="kpis stagger-grid">
        <div className="card kpi black">
          <div className="klabel">
            <span>Screening outcome</span>
            <Icon name="shield" />
          </div>
          <div className="big" style={{ fontSize: '26px' }}>
            {screening.status}
          </div>
          <div className="kpi-foot">
            <div className="meta">{rankMetaText}</div>
            <Badge variant="live" dark>
              v{screening.criteria_version}
            </Badge>
          </div>
        </div>

        <div className="card kpi">
          <div className="klabel">
            <span>Screening score</span>
            <Icon name="chart" />
          </div>
          <div className="big">
            {screening.score === null || screening.score === undefined
              ? '—'
              : `${screening.score}/100`}
          </div>
          <div className="kpi-foot">
            <div className="meta">
              Required threshold: {screening.threshold_used ?? '—'}/100
            </div>
            <Badge variant="baseline">
              {screening.experience_band_label || 'Not scored'}
            </Badge>
          </div>
        </div>

        <div className="card kpi">
          <div className="klabel">
            <span>Parsing confidence</span>
            <Icon name="file" />
          </div>
          <div className="big">{resume.parsing_confidence.toFixed(2)}</div>
          <div className="kpi-foot">
            <div className="meta">
              Cutoff: 0.60 ({resume.parsing_status}
              {resume.manual_verified ? ' · verified' : ''})
            </div>
            <Badge variant={resume.parsing_confidence >= 0.6 || resume.manual_verified ? 'live' : 'preview'}>
              {resume.file_type.toUpperCase()}
            </Badge>
          </div>
        </div>

        <div className="card kpi">
          <div className="klabel">
            <span>Location &amp; remote</span>
            <Icon name="mapPin" />
          </div>
          <div className="big" style={{ fontSize: '20px' }}>
            {candidate.location || 'Not detected'}
          </div>
          <div className="kpi-foot">
            <div className="meta">
              Job: {job.location} ({job.remote_eligible ? 'Remote allowed' : 'On-site only'})
            </div>
          </div>
        </div>
      </div>

      <div className="explanation-banner" style={{ marginBottom: '16px' }}>
        <b>Decision explanation:</b> {screening.explanation}
        {screening.tie_note && (
          <div style={{ marginTop: '6px', opacity: 0.9 }}>
            <b>Tie handling:</b> {screening.tie_note}
          </div>
        )}
      </div>

      {other_applications && other_applications.length > 0 && (
        <div className="card" style={{ marginBottom: '16px', padding: '14px 18px' }}>
          <div className="cardhead" style={{ marginBottom: '8px' }}>
            <div>
              <h3 style={{ margin: 0, fontSize: '14px' }}>
                Other applications from {candidate.candidate_code} ({candidate.total_applications_count} total)
              </h3>
              <div className="subtle">
                One shared candidate identity with independent per-job screening outcomes
              </div>
            </div>
            <Badge variant="live">Multi-application</Badge>
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
            {other_applications.map((sib) => (
              <button
                key={sib.id}
                type="button"
                className="secondary"
                onClick={() => navigate(`/candidates/${sib.id}`)}
              >
                {sib.application_code} · {sib.job_code} ({sib.job_title}) — {sib.status}
                {sib.score !== null ? ` (${sib.score}/100)` : ''}
              </button>
            ))}
          </div>
        </div>
      )}

      {submitted_details && (
        <div className="card" style={{ marginBottom: '16px' }}>
          <div className="cardhead" style={{ marginBottom: '10px' }}>
            <div>
              <h2>Careers portal submission vs. extracted resume</h2>
              <div className="subtle">Both candidate-submitted and resume-parsed records are preserved</div>
            </div>
            <Badge variant={submitted_details.discrepancies.length > 0 ? 'preview' : 'live'}>
              {submitted_details.discrepancies.length > 0 ? 'Discrepancy flagged' : 'Verified match'}
            </Badge>
          </div>
          {submitted_details.discrepancies.length > 0 && (
            <div className="disclosure-banner" style={{ marginBottom: '12px' }}>
              <Icon name="alert" />
              <div>{submitted_details.discrepancies.join(' ')}</div>
            </div>
          )}
          <div className="panelgrid">
            <div style={{ fontSize: '13px', display: 'grid', gap: '6px' }}>
              <b>Portal form submitted</b>
              <div className="subtle">Name: {submitted_details.full_name || '—'}</div>
              <div className="subtle">Email: {submitted_details.email || '—'}</div>
              <div className="subtle">Phone: {submitted_details.phone || '—'}</div>
            </div>
            <div style={{ fontSize: '13px', display: 'grid', gap: '6px' }}>
              <b>Resume parser extracted</b>
              <div className="subtle">Name: {submitted_details.parsed_name || 'Not extracted'}</div>
              <div className="subtle">Email: {submitted_details.parsed_email || 'Not extracted'}</div>
              <div className="subtle">Phone: {submitted_details.parsed_phone || 'Not extracted'}</div>
            </div>
          </div>
        </div>
      )}

      <div className="panelgrid">
        <div className="card" style={{ display: 'grid', gap: '14px' }}>
          <div className="cardhead">
            <h2>Extracted candidate details</h2>
            <Badge variant="live">Deterministic parser</Badge>
          </div>

          <div style={{ display: 'grid', gap: '8px', fontSize: '13px' }}>
            <div className="audit-line" style={{ marginTop: 0 }}>
              <span className="subtle">Email</span>
              <b>{candidate.email || 'Not extracted'}</b>
            </div>
            <div className="audit-line" style={{ marginTop: 0 }}>
              <span className="subtle">Phone</span>
              <b>{candidate.phone || 'Not extracted'}</b>
            </div>
            <div className="audit-line" style={{ marginTop: 0 }}>
              <span className="subtle">Extracted experience</span>
              <b>
                {candidate.experience_years === null || candidate.experience_years === undefined
                  ? 'Not extracted'
                  : `${candidate.experience_years} years`}
              </b>
            </div>
            <div className="audit-line" style={{ marginTop: 0 }}>
              <span className="subtle">Matched experience band</span>
              <b>{screening.experience_band_label || 'Not scored'}</b>
            </div>
            <div className="audit-line" style={{ marginTop: 0 }}>
              <span className="subtle">Location match</span>
              <b>
                {screening.location_matched === null
                  ? 'Pending'
                  : screening.location_matched
                  ? 'Matched'
                  : job.remote_eligible
                  ? 'Remote eligible'
                  : 'Mismatch'}
              </b>
            </div>
          </div>

          <div>
            <div className="subtle" style={{ marginBottom: '6px' }}>
              Mandatory skills evaluation
            </div>
            <div className="skill-tags">
              {(screening.matched_skills || []).map((skill) => (
                <span className="tag-chip matched" key={`m-${skill}`}>
                  Matched: {skill}
                </span>
              ))}
              {(screening.missing_skills || []).map((skill) => (
                <span className="tag-chip missing" key={`x-${skill}`}>
                  Missing: {skill}
                </span>
              ))}
              {screening.matched_skills.length === 0 && screening.missing_skills.length === 0 && (
                <span className="subtle">Pending manual verification</span>
              )}
            </div>
          </div>

          <div>
            <div className="subtle" style={{ marginBottom: '6px' }}>
              All extracted skills
            </div>
            <div className="skill-tags">
              {candidate.skills.length > 0 ? (
                candidate.skills.map((skill) => (
                  <span className="tag-chip" key={skill}>
                    {skill}
                  </span>
                ))
              ) : (
                <span className="subtle">None extracted</span>
              )}
            </div>
          </div>
        </div>

        <div className="card" style={{ display: 'grid', gap: '12px' }}>
          <div className="cardhead">
            <div>
              <h2>Original resume preview</h2>
              <div className="subtle">{resume.original_filename}</div>
            </div>
            <button type="button" className="secondary" onClick={handleDownloadOriginal}>
              <Icon name="download" /> Original
            </button>
          </div>
          {resume.parsing_reasons.length > 0 && (
            <div className="disclosure-banner">
              <Icon name="alert" />
              <div>
                <b>Parser notes:</b> {resume.parsing_reasons.join('; ')}
              </div>
            </div>
          )}
          <pre className="resume-preview">
            {resume.extracted_text || 'No readable text could be extracted from this file.'}
          </pre>
        </div>
      </div>

      <div className="card data-card">
        <div className="cardhead">
          <div>
            <h2>Screening history</h2>
            <div className="subtle">Immutable evaluation records preserved across rescreening</div>
          </div>
          <Badge variant="live">{screening_history.length} record(s)</Badge>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Source</th>
                <th>Criteria</th>
                <th>Score</th>
                <th>Threshold</th>
                <th>Decision</th>
                <th>Explanation</th>
              </tr>
            </thead>
            <tbody>
              {screening_history.map((rec) => (
                <tr key={rec.id}>
                  <td>{formatDateTime(rec.created_at)}</td>
                  <td>{rec.trigger_source === 'manual_rescreen' ? `Manual (${rec.triggered_by})` : rec.trigger_source}</td>
                  <td>
                    <span className="version-pill">v{rec.criteria_version}</span>
                  </td>
                  <td>{rec.score === null ? '—' : `${rec.score}/100`}</td>
                  <td>{rec.threshold_used}/100</td>
                  <td>
                    <span className={`status ${rec.decision_type}`}>{rec.decision}</span>
                  </td>
                  <td style={{ whiteSpace: 'normal', minWidth: '220px' }}>{rec.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {manual_reviews.length > 0 && (
        <div className="card" style={{ marginTop: '16px' }}>
          <div className="cardhead" style={{ marginBottom: '12px' }}>
            <h2>Manual review corrections</h2>
            <Badge variant="live">{manual_reviews.length} edit(s)</Badge>
          </div>
          <div className="timeline">
            {manual_reviews.map((mr) => (
              <div className="timeline-item latest" key={mr.id}>
                <div className="cardhead" style={{ marginBottom: '6px' }}>
                  <b>
                    Verified by {mr.reviewer_name} ({mr.reviewer_email})
                  </b>
                  <span className="subtle">{formatDateTime(mr.created_at)}</span>
                </div>
                {mr.reviewer_notes && (
                  <p className="muted-note" style={{ margin: '0 0 8px' }}>
                    Notes: {mr.reviewer_notes}
                  </p>
                )}
                <div className="subtle">
                  Original: {JSON.stringify(mr.original_values)} → Corrected:{' '}
                  {JSON.stringify(mr.corrected_values)}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
