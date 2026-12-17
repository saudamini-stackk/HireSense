/**
 * Manual Review queue for failed or low-confidence resume parses.
 * Lets recruiters verify extracted fields from the original resume and trigger rescreening
 * while preserving historical screening records.
 */

import { useCallback, useEffect, useState } from 'react';
import { apiDownloadBlob, apiRequest } from '../api/client';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Badge from '../components/ui/Badge';
import EmptyState from '../components/ui/EmptyState';
import { Skeleton } from '../components/ui/Skeleton';
import { formatLocalDateTime } from '../utils/dateTime';

const formatDateTime = (isoString) => formatLocalDateTime(isoString);

export default function ManualReviewPage({ onToast }) {
  const [queue, setQueue] = useState([]);
  const [recentReviews, setRecentReviews] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [location, setLocation] = useState('');
  const [experienceYears, setExperienceYears] = useState('');
  const [skills, setSkills] = useState([]);
  const [skillInput, setSkillInput] = useState('');
  const [reviewerNotes, setReviewerNotes] = useState('');
  const [formError, setFormError] = useState('');

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest('/api/manual-review');
      const items = data.queue || [];
      setQueue(items);
      setRecentReviews(data.recent_reviews || []);
      setSelectedId((prev) => {
        if (prev && items.some((item) => item.id === prev)) return prev;
        return items[0] ? items[0].id : null;
      });
    } catch (err) {
      onToast?.(err.message || 'Unable to load manual review queue.', 'error');
    } finally {
      setLoading(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  const selectedItem = queue.find((item) => item.id === selectedId) || null;

  useEffect(() => {
    setFormError('');
    setSkillInput('');
    setReviewerNotes('');
    if (!selectedItem) return;
    const fields = selectedItem.extracted_fields;
    setFullName(fields.full_name || '');
    setEmail(fields.email || '');
    setPhone(fields.phone || '');
    setLocation(fields.location || '');
    setExperienceYears(
      fields.experience_years === '' || fields.experience_years === null
        ? ''
        : String(fields.experience_years)
    );
    setSkills(fields.skills || []);
  }, [selectedItem?.id]);

  const addSkillsFromInput = () => {
    const parts = skillInput.split(',');
    const next = [...skills];
    const seen = new Set(next.map((s) => s.toLowerCase()));
    for (const part of parts) {
      const cleaned = part.trim();
      if (cleaned && !seen.has(cleaned.toLowerCase())) {
        seen.add(cleaned.toLowerCase());
        next.push(cleaned);
      }
    }
    setSkills(next);
    setSkillInput('');
  };

  const handleRescreen = async (event) => {
    event.preventDefault();
    if (!selectedItem) return;
    setFormError('');

    if (fullName.trim().length < 2) {
      setFormError('Candidate full name is required.');
      return;
    }
    if (skills.length === 0) {
      setFormError('Add at least one skill before rescreening.');
      return;
    }
    const expVal = Number(experienceYears);
    if (experienceYears === '' || Number.isNaN(expVal) || expVal < 0 || expVal > 50) {
      setFormError('Enter valid total experience years (0–50).');
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest(`/api/manual-review/${selectedItem.id}/rescreen`, {
        method: 'POST',
        body: {
          full_name: fullName.trim(),
          email: email.trim() || null,
          phone: phone.trim() || null,
          location: location.trim() || null,
          skills,
          experience_years: expVal,
          reviewer_notes: reviewerNotes.trim(),
        },
      });
      onToast?.(
        `${res.candidate_code} verified and rescreened: ${res.new_decision}${
          res.new_score !== null ? ` (${res.new_score}/100)` : ''
        }`
      );
      await loadQueue();
    } catch (err) {
      setFormError(err.message || 'Rescreening failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Manual review"
        description="Inspect low-confidence or failed resume parses, verify extracted fields, and rescreen."
        actions={<Badge variant="live">{queue.length} awaiting review</Badge>}
      />

      {loading ? (
        <div className="card">
          <Skeleton height={240} />
        </div>
      ) : queue.length === 0 ? (
        <div className="card">
          <EmptyState
            icon="check"
            title="Manual review queue is clear"
            description="All uploaded applications have either passed automated parsing (≥ 0.60 confidence) or been manually verified and rescreened."
          />
        </div>
      ) : (
        <div className="review-split">
          <div style={{ display: 'grid', gap: '10px' }}>
            {queue.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`queue-item${item.id === selectedId ? ' selected' : ''}`}
                onClick={() => setSelectedId(item.id)}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px' }}>
                  <b>{item.extracted_fields.full_name || item.original_filename}</b>
                  <span className="status review">Conf {item.parsing_confidence.toFixed(2)}</span>
                </div>
                <div className="subtle">
                  {item.candidate_code} · {item.job_code} ({item.job_title})
                </div>
                <div className="subtle" style={{ fontSize: '11.5px' }}>
                  {item.original_filename} · {item.date}
                </div>
              </button>
            ))}
          </div>

          {selectedItem && (
            <div className="card" style={{ display: 'grid', gap: '16px' }}>
              <div className="cardhead">
                <div>
                  <h2>
                    {selectedItem.candidate_code} · {selectedItem.job_title}
                  </h2>
                  <div className="subtle">
                    {selectedItem.application_code} · Confidence{' '}
                    <b>{selectedItem.parsing_confidence.toFixed(2)}</b> ({selectedItem.parsing_status})
                  </div>
                </div>
                <button
                  type="button"
                  className="secondary"
                  onClick={() =>
                    apiDownloadBlob(
                      `/api/applications/${selectedItem.id}/file`,
                      selectedItem.original_filename
                    )
                  }
                >
                  <Icon name="download" /> Original file
                </button>
              </div>

              <div className="disclosure-banner">
                <Icon name="alert" />
                <div>
                  <b>Why routed to manual review:</b>{' '}
                  {selectedItem.parsing_reasons.length > 0
                    ? selectedItem.parsing_reasons.join('; ')
                    : selectedItem.explanation}
                </div>
              </div>

              <div>
                <div className="subtle" style={{ marginBottom: '6px' }}>
                  Original extracted resume preview ({selectedItem.original_filename})
                </div>
                <pre className="resume-preview">
                  {selectedItem.extracted_text ||
                    'No readable text could be extracted. Inspect original file or enter verified details below.'}
                </pre>
              </div>

              <form onSubmit={handleRescreen} style={{ display: 'grid', gap: '12px' }}>
                {formError && (
                  <div className="form-error-banner" role="alert">
                    {formError}
                  </div>
                )}

                <div className="form-grid-2">
                  <div className="form-field">
                    <label htmlFor="mr-name">Full name</label>
                    <input
                      id="mr-name"
                      className="field-input"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                    />
                  </div>
                  <div className="form-field">
                    <label htmlFor="mr-email">Email</label>
                    <input
                      id="mr-email"
                      type="email"
                      className="field-input"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                    />
                  </div>
                </div>

                <div className="form-grid-2" style={{ gridTemplateColumns: '1fr 1fr 0.8fr' }}>
                  <div className="form-field">
                    <label htmlFor="mr-phone">Phone</label>
                    <input
                      id="mr-phone"
                      className="field-input"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                    />
                  </div>
                  <div className="form-field">
                    <label htmlFor="mr-location">
                      Location {selectedItem.remote_eligible ? '(Remote allowed)' : '(Required on-site)'}
                    </label>
                    <input
                      id="mr-location"
                      className="field-input"
                      placeholder="e.g. Hyderabad, IN"
                      value={location}
                      onChange={(e) => setLocation(e.target.value)}
                    />
                  </div>
                  <div className="form-field">
                    <label htmlFor="mr-exp">Experience (yrs)</label>
                    <input
                      id="mr-exp"
                      type="number"
                      step="0.5"
                      min={0}
                      max={50}
                      className="field-input"
                      placeholder="e.g. 3.5"
                      value={experienceYears}
                      onChange={(e) => setExperienceYears(e.target.value)}
                      required
                    />
                  </div>
                </div>

                <div className="form-field">
                  <label htmlFor="mr-skill-input">Verified skills</label>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <input
                      id="mr-skill-input"
                      className="field-input"
                      style={{ flex: 1 }}
                      placeholder="Add skill and press Enter"
                      value={skillInput}
                      onChange={(e) => setSkillInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.preventDefault();
                          addSkillsFromInput();
                        }
                      }}
                    />
                    <button type="button" className="secondary" onClick={addSkillsFromInput}>
                      Add
                    </button>
                  </div>
                  <div className="skill-tags" style={{ marginTop: '6px' }}>
                    {skills.map((skill) => (
                      <span className="tag-chip" key={skill}>
                        {skill}
                        <button
                          type="button"
                          aria-label={`Remove ${skill}`}
                          onClick={() => setSkills((prev) => prev.filter((s) => s !== skill))}
                        >
                          <Icon name="close" />
                        </button>
                      </span>
                    ))}
                  </div>
                </div>

                <div className="form-field">
                  <label htmlFor="mr-notes">Reviewer notes</label>
                  <textarea
                    id="mr-notes"
                    className="field-textarea"
                    style={{ minHeight: '68px' }}
                    placeholder="Document manual verification basis for audit traceability..."
                    value={reviewerNotes}
                    onChange={(e) => setReviewerNotes(e.target.value)}
                  />
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <button type="submit" className="primary" disabled={submitting}>
                    <Icon name="check" />
                    {submitting ? 'Rescreening...' : 'Verify & rescreen'}
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>
      )}

      {recentReviews.length > 0 && (
        <div className="card data-card">
          <div className="cardhead">
            <div>
              <h2>Recent manual review decisions</h2>
              <div className="subtle">Preserved verification history with original vs. corrected values</div>
            </div>
            <Badge variant="live">{recentReviews.length} verified</Badge>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Candidate</th>
                  <th>Job</th>
                  <th>Reviewer</th>
                  <th>Outcome</th>
                  <th>Score</th>
                  <th>Notes</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {recentReviews.map((mr) => (
                  <tr key={mr.id}>
                    <td>
                      <b>{mr.candidate_name}</b>
                      <div className="subtle" style={{ fontSize: '11px' }}>
                        {mr.candidate_code}
                      </div>
                    </td>
                    <td>{mr.job_title}</td>
                    <td>{mr.reviewer_name}</td>
                    <td>
                      <span
                        className={`status ${
                          mr.new_decision === 'Shortlisted'
                            ? 'short'
                            : mr.new_decision === 'Waitlisted'
                            ? 'wait'
                            : 'reject'
                        }`}
                      >
                        {mr.new_decision}
                      </span>
                    </td>
                    <td>{mr.new_score === null ? '—' : `${mr.new_score}/100`}</td>
                    <td style={{ whiteSpace: 'normal', maxWidth: '240px' }}>
                      {mr.reviewer_notes || '—'}
                    </td>
                    <td>{formatDateTime(mr.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
