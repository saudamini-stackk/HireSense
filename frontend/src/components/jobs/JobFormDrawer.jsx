import { useEffect, useState } from 'react';
import Icon from '../Icon';
import Drawer from '../ui/Drawer';

const DEFAULT_BANDS = [
  { label: '0–2 years', min_years: 0, max_years: 2, score: 65 },
  { label: '2–5 years', min_years: 2, max_years: 5, score: 85 },
  { label: '5+ years', min_years: 5, max_years: '', score: 95 },
];

export default function JobFormDrawer({
  open,
  mode, // 'create' | 'edit' | 'criteria'
  initialJob,
  submitting,
  onClose,
  onSubmit,
}) {
  const [title, setTitle] = useState('');
  const [department, setDepartment] = useState('');
  const [location, setLocation] = useState('');
  const [remoteEligible, setRemoteEligible] = useState(false);
  const [description, setDescription] = useState('');

  const [skills, setSkills] = useState([]);
  const [skillInput, setSkillInput] = useState('');
  const [threshold, setThreshold] = useState(70);
  const [bands, setBands] = useState(DEFAULT_BANDS);
  const [changeNote, setChangeNote] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    setError('');
    setSkillInput('');
    setChangeNote('');

    if ((mode === 'edit' || mode === 'criteria') && initialJob) {
      setTitle(initialJob.title || '');
      setDepartment(initialJob.department || '');
      setLocation(initialJob.location || '');
      setRemoteEligible(Boolean(initialJob.remote_eligible));
      setDescription(initialJob.description || '');

      const criteria = initialJob.active_criteria;
      if (criteria) {
        setSkills(criteria.mandatory_skills || []);
        setThreshold(criteria.screening_threshold ?? 70);
        setBands(
          (criteria.experience_bands || DEFAULT_BANDS).map((b) => ({
            label: b.label,
            min_years: b.min_years,
            max_years: b.max_years === null || b.max_years === undefined ? '' : b.max_years,
            score: b.score,
          }))
        );
      } else {
        setSkills([]);
        setThreshold(70);
        setBands(DEFAULT_BANDS);
      }
    } else {
      setTitle('');
      setDepartment('');
      setLocation('');
      setRemoteEligible(false);
      setDescription('');
      setSkills(['Python', 'SQL']);
      setThreshold(70);
      setBands(DEFAULT_BANDS);
    }
  }, [open, mode, initialJob]);

  const addSkillsFromInput = () => {
    setError('');
    const rawParts = skillInput.split(',');
    const next = [...skills];
    const seen = new Set(next.map((s) => s.toLowerCase()));

    for (const part of rawParts) {
      const cleaned = part.trim();
      if (!cleaned) continue;
      if (seen.has(cleaned.toLowerCase())) {
        setError(`Duplicate mandatory skill: "${cleaned}".`);
        return;
      }
      seen.add(cleaned.toLowerCase());
      next.push(cleaned);
    }
    setSkills(next);
    setSkillInput('');
  };

  const removeSkill = (target) => {
    setSkills((prev) => prev.filter((s) => s !== target));
  };

  const updateBand = (index, field, value) => {
    setBands((prev) =>
      prev.map((band, idx) => (idx === index ? { ...band, [field]: value } : band))
    );
  };

  const addBand = () => {
    setBands((prev) => [
      ...prev,
      { label: '', min_years: 0, max_years: '', score: 75 },
    ]);
  };

  const removeBand = (index) => {
    setBands((prev) => prev.filter((_, idx) => idx !== index));
  };

  const validateAndBuildPayload = () => {
    if (mode !== 'criteria') {
      if (title.trim().length < 2) return { err: 'Job title must be at least 2 characters.' };
      if (department.trim().length < 2) return { err: 'Department is required.' };
      if (location.trim().length < 2) return { err: 'Location is required.' };
      if (description.trim().length < 10) {
        return { err: 'Job description must be at least 10 characters.' };
      }
    }

    if (skills.length === 0) {
      return { err: 'Add at least one mandatory skill.' };
    }

    const parsedThreshold = Number(threshold);
    if (Number.isNaN(parsedThreshold) || parsedThreshold < 0 || parsedThreshold > 100) {
      return { err: 'Screening threshold must be between 0 and 100.' };
    }

    if (bands.length === 0) {
      return { err: 'Define at least one experience band.' };
    }

    const normalizedBands = [];
    for (const b of bands) {
      const label = String(b.label || '').trim();
      const minYears = Number(b.min_years);
      const maxYears =
        b.max_years === '' || b.max_years === null || b.max_years === undefined
          ? null
          : Number(b.max_years);
      const score = Number(b.score);

      if (!label) return { err: 'Every experience band requires a label.' };
      if (Number.isNaN(minYears) || minYears < 0) {
        return { err: `Band "${label}": min years must be 0 or greater.` };
      }
      if (maxYears !== null && (Number.isNaN(maxYears) || maxYears <= minYears)) {
        return { err: `Band "${label}": max years must exceed min years.` };
      }
      if (Number.isNaN(score) || score < 0 || score > 100 || !Number.isInteger(score)) {
        return { err: `Band "${label}": score must be a whole number from 0 to 100.` };
      }
      normalizedBands.push({
        label,
        min_years: minYears,
        max_years: maxYears,
        score,
      });
    }

    const sorted = [...normalizedBands].sort((a, b) => a.min_years - b.min_years);
    if (sorted[0].min_years !== 0) {
      return { err: 'Experience bands must start at 0 years without gaps.' };
    }
    if (sorted[sorted.length - 1].max_years !== null) {
      return {
        err: `Highest band "${sorted[sorted.length - 1].label}" must leave max years blank for ${sorted[sorted.length - 1].min_years}+ years.`,
      };
    }
    for (let i = 0; i < sorted.length; i += 1) {
      if (sorted[i].max_years === null && i < sorted.length - 1) {
        return { err: `Open-ended band "${sorted[i].label}" must be the highest range.` };
      }
      if (i > 0 && sorted[i - 1].max_years !== null) {
        if (sorted[i].min_years < sorted[i - 1].max_years) {
          return {
            err: `Experience bands "${sorted[i - 1].label}" and "${sorted[i].label}" overlap.`,
          };
        }
        if (sorted[i].min_years > sorted[i - 1].max_years) {
          return {
            err: `Gap detected between "${sorted[i - 1].label}" (ends at ${sorted[i - 1].max_years}) and "${sorted[i].label}" (starts at ${sorted[i].min_years}).`,
          };
        }
      }
    }

    const criteriaPayload = {
      mandatory_skills: skills,
      experience_bands: sorted,
      screening_threshold: Math.round(parsedThreshold),
      change_note: changeNote.trim() || null,
    };

    if (mode === 'criteria') {
      return { payload: criteriaPayload };
    }

    return {
      payload: {
        title: title.trim(),
        department: department.trim(),
        location: location.trim(),
        remote_eligible: remoteEligible,
        description: description.trim(),
        ...criteriaPayload,
      },
    };
  };

  const handleFormSubmit = async (event) => {
    event.preventDefault();
    setError('');
    const { payload, err } = validateAndBuildPayload();
    if (err) {
      setError(err);
      return;
    }

    try {
      await onSubmit(payload);
    } catch (apiErr) {
      setError(apiErr.message || 'Unable to save job changes.');
    }
  };

  const drawerTitle =
    mode === 'create'
      ? 'Create job opening'
      : mode === 'criteria'
      ? `Configure criteria · ${initialJob?.job_code || ''}`
      : `Edit job · ${initialJob?.job_code || ''}`;

  const drawerSubtitle =
    mode === 'criteria'
      ? `Saving creates version v${(initialJob?.current_version || 1) + 1} while preserving earlier versions.`
      : mode === 'edit'
      ? 'Editing criteria fields automatically generates a new versioned snapshot.'
      : 'Define role metadata and initial v1 screening criteria.';

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={drawerTitle}
      subtitle={drawerSubtitle}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button
            type="submit"
            form="job-form-drawer"
            className="primary"
            disabled={submitting}
          >
            {submitting
              ? 'Saving...'
              : mode === 'create'
              ? 'Create job opening'
              : mode === 'criteria'
              ? 'Save criteria version'
              : 'Save changes'}
          </button>
        </>
      }
    >
      <form id="job-form-drawer" onSubmit={handleFormSubmit} style={{ display: 'grid', gap: '16px' }}>
        {error && (
          <div className="form-error-banner" role="alert">
            {error}
          </div>
        )}

        {mode !== 'criteria' && (
          <>
            <div className="form-grid-2">
              <div className="form-field">
                <label htmlFor="job-title">Job title</label>
                <input
                  id="job-title"
                  className="field-input"
                  placeholder="e.g. Platform Engineer"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="job-department">Department</label>
                <input
                  id="job-department"
                  className="field-input"
                  placeholder="e.g. Engineering"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="form-grid-2" style={{ alignItems: 'end' }}>
              <div className="form-field">
                <label htmlFor="job-location">Location</label>
                <input
                  id="job-location"
                  className="field-input"
                  placeholder="e.g. Bengaluru, IN"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  required
                />
              </div>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={remoteEligible}
                  onChange={(e) => setRemoteEligible(e.target.checked)}
                />
                Remote work eligible
              </label>
            </div>

            <div className="form-field">
              <label htmlFor="job-description">Job description</label>
              <textarea
                id="job-description"
                className="field-textarea"
                placeholder="Summarize core responsibilities and role expectations..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
              />
            </div>
          </>
        )}

        <div className={mode !== 'criteria' ? 'section-divider' : ''} style={{ display: 'grid', gap: '14px' }}>
          <div className="form-field">
            <label htmlFor="skill-input">Mandatory skills</label>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                id="skill-input"
                className="field-input"
                style={{ flex: 1 }}
                placeholder="Type a skill and press Enter (e.g. React, SQL)"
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
                    onClick={() => removeSkill(skill)}
                  >
                    <Icon name="close" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          <div className="form-field">
            <label htmlFor="screening-threshold">
              Screening score threshold: <b>{threshold}/100</b>
            </label>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <input
                id="screening-threshold"
                type="range"
                min={0}
                max={100}
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                style={{ flex: 1, accentColor: '#171717' }}
              />
              <input
                type="number"
                className="field-input"
                aria-label="Screening score threshold number"
                min={0}
                max={100}
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                style={{ width: '76px' }}
              />
            </div>
          </div>

          <div className="form-field">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <label>Experience bands &amp; scores</label>
              <button type="button" className="ghost-btn" onClick={addBand}>
                <Icon name="plus" /> Add band
              </button>
            </div>
            <div
              className="subtle"
              style={{
                display: 'grid',
                gridTemplateColumns: '1.4fr 0.8fr 0.8fr 0.8fr 32px',
                gap: '8px',
                fontSize: '11px',
              }}
            >
              <span>Label</span>
              <span>Min yrs</span>
              <span>Max yrs</span>
              <span>Score</span>
              <span />
            </div>
            {bands.map((band, idx) => (
              <div className="band-row" key={idx}>
                <input
                  className="field-input"
                  placeholder="e.g. 2–5 years"
                  aria-label={`Band ${idx + 1} label`}
                  value={band.label}
                  onChange={(e) => updateBand(idx, 'label', e.target.value)}
                />
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  className="field-input"
                  aria-label={`Band ${idx + 1} minimum years`}
                  value={band.min_years}
                  onChange={(e) => updateBand(idx, 'min_years', e.target.value)}
                />
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  placeholder="∞"
                  className="field-input"
                  aria-label={`Band ${idx + 1} maximum years`}
                  value={band.max_years}
                  onChange={(e) => updateBand(idx, 'max_years', e.target.value)}
                />
                <input
                  type="number"
                  min={0}
                  max={100}
                  className="field-input"
                  aria-label={`Band ${idx + 1} score`}
                  value={band.score}
                  onChange={(e) => updateBand(idx, 'score', e.target.value)}
                />
                <button
                  type="button"
                  className="ghost-btn"
                  aria-label={`Remove band ${idx + 1}`}
                  disabled={bands.length <= 1}
                  onClick={() => removeBand(idx)}
                >
                  <Icon name="close" />
                </button>
              </div>
            ))}
            <div className="subtle">
              Interval convention: [min inclusive, max exclusive) with no gaps or overlaps starting at 0; leave max blank on the highest band for min+ years.
            </div>
          </div>

          <div className="form-field">
            <label htmlFor="change-note">Criteria change note (for audit trail)</label>
            <input
              id="change-note"
              className="field-input"
              placeholder={
                mode === 'create'
                  ? 'Initial screening criteria'
                  : 'Reason for updating screening criteria...'
              }
              value={changeNote}
              onChange={(e) => setChangeNote(e.target.value)}
            />
          </div>
        </div>
      </form>
    </Drawer>
  );
}
