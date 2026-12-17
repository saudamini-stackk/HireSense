import { useEffect, useRef, useState } from 'react';
import Icon from '../Icon';
import { formatLocalDate } from '../../utils/dateTime';

const formatDate = (isoString) => formatLocalDate(isoString);

export default function JobCard({
  job,
  onViewDetails,
  onEditJob,
  onConfigureCriteria,
  onRequestToggleStatus,
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const handleClickOutside = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [menuOpen]);

  const criteria = job.active_criteria;
  const skills = criteria?.mandatory_skills || [];
  const visibleSkills = skills.slice(0, 4);
  const extraSkills = skills.length - visibleSkills.length;
  const isClosed = job.status === 'closed';

  return (
    <article className={`job-card${isClosed ? ' closed-card' : ''}`}>
      <div className="job-card-top">
        <div>
          <div className="job-code">
            {job.job_code} · {job.department}
          </div>
          <button
            type="button"
            className="job-title-btn"
            onClick={() => onViewDetails(job)}
          >
            {job.title}
          </button>
        </div>
        <div className="job-badges">
          <span className="version-pill">v{job.current_version}</span>
          <span className={`status ${job.status}`}>
            {isClosed ? 'Closed' : 'Active'}
          </span>
        </div>
      </div>

      <div className="job-meta-row">
        <span className="job-meta-item">
          <Icon name="mapPin" />
          {job.location}
        </span>
        <span className="job-meta-item">
          <Icon name="globe" />
          {job.remote_eligible ? 'Remote eligible' : 'On-site'}
        </span>
        <span className="job-meta-item">
          <Icon name="clock" />
          Updated {formatDate(job.updated_at)}
        </span>
      </div>

      <div className="skill-tags" aria-label="Mandatory skills">
        {visibleSkills.map((skill) => (
          <span className="tag-chip" key={skill}>
            {skill}
          </span>
        ))}
        {extraSkills > 0 && <span className="tag-chip">+{extraSkills} more</span>}
      </div>

      <div className="job-stats-strip">
        <div className="job-stat-cell">
          <small>Threshold</small>
          <strong>{criteria ? `${criteria.screening_threshold}/100` : '—'}</strong>
        </div>
        <div className="job-stat-cell">
          <small>Exp. bands</small>
          <strong>{criteria ? `${criteria.experience_bands.length} tiers` : '—'}</strong>
        </div>
        <div className="job-stat-cell">
          <small>Applications</small>
          <strong>{job.application_count}</strong>
        </div>
      </div>

      <div className="job-card-actions">
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="secondary"
            onClick={() => onViewDetails(job)}
          >
            Details &amp; history
          </button>
          <button
            type="button"
            className="ghost-btn"
            onClick={() => onConfigureCriteria(job)}
          >
            <Icon name="sliders" /> Criteria
          </button>
        </div>

        <div className="menu-wrap" ref={menuRef}>
          <button
            type="button"
            className="ghost-btn"
            aria-label={`Actions for ${job.title}`}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((prev) => !prev)}
          >
            <Icon name="more" />
          </button>
          {menuOpen && (
            <div className="dropdown-menu" role="menu">
              <button
                type="button"
                className="dropdown-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onViewDetails(job);
                }}
              >
                <Icon name="file" /> View details
              </button>
              <button
                type="button"
                className="dropdown-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onEditJob(job);
                }}
              >
                <Icon name="edit" /> Edit job
              </button>
              <button
                type="button"
                className="dropdown-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onConfigureCriteria(job);
                }}
              >
                <Icon name="sliders" /> Configure criteria
              </button>
              <button
                type="button"
                className={`dropdown-item${isClosed ? '' : ' danger'}`}
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onRequestToggleStatus(job);
                }}
              >
                <Icon name={isClosed ? 'reopen' : 'archive'} />
                {isClosed ? 'Reopen job' : 'Close job'}
              </button>
            </div>
          )}
        </div>
      </div>
    </article>
  );
}
