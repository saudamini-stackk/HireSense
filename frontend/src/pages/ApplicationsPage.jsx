/**
 * Recruiter Resume Intake page supporting Job-specific upload and Smart bulk multi-role staging.
 * Resumes in smart bulk mode remain staged until unambiguous role intent or manual confirmation completes.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiRequest, apiUpload } from '../api/client';
import CandidateTable from '../components/CandidateTable';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Badge from '../components/ui/Badge';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import Pagination from '../components/ui/Pagination';
import { Skeleton } from '../components/ui/Skeleton';

const ALLOWED_EXTENSIONS = new Set(['pdf', 'docx', 'txt']);
const MAX_SIZE_BYTES = 5 * 1024 * 1024;

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function assignmentStatusClass(status) {
  if (status === 'Explicit Match' || status === 'Confirmed') return 'short';
  if (status === 'Suggested Match') return 'review';
  if (status === 'Needs Confirmation') return 'wait';
  if (status === 'Duplicate') return 'reject';
  return 'closed';
}

export default function ApplicationsPage({ onToast }) {
  const navigate = useNavigate();
  const fileInputRef = useRef(null);

  const replaceInputRef = useRef(null);
  const [replaceIndex, setReplaceIndex] = useState(null);

  const [intakeMode, setIntakeMode] = useState('job'); // 'job' | 'smart'
  const [activeJobs, setActiveJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState('');
  const [applications, setApplications] = useState([]);
  const [intakeData, setIntakeData] = useState({ pending: [], resolved: [], pending_count: 0 });
  const [draftAssignments, setDraftAssignments] = useState({});
  const [loadingList, setLoadingList] = useState(true);

  const [queuedFiles, setQueuedFiles] = useState([]);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadResults, setUploadResults] = useState(null);
  const [smartResults, setSmartResults] = useState(null);
  const [confirmingId, setConfirmingId] = useState(null);
  const [bulkConfirming, setBulkConfirming] = useState(false);
  const [validationError, setValidationError] = useState('');
  const [appsPage, setAppsPage] = useState(1);

  const loadData = useCallback(async () => {
    setLoadingList(true);
    try {
      const [jobsData, appsData, stagingData] = await Promise.all([
        apiRequest('/api/jobs?status=active'),
        apiRequest('/api/applications?limit=100'),
        apiRequest('/api/intake'),
      ]);
      const jobs = jobsData.jobs || [];
      setActiveJobs(jobs);
      setSelectedJobId((prev) => prev || (jobs[0] ? String(jobs[0].id) : ''));
      setApplications(appsData.applications || []);
      setIntakeData(stagingData);

      const initialDrafts = {};
      for (const item of stagingData.pending || []) {
        const chosen = item.assigned_job_id || item.suggested_job_id || '';
        initialDrafts[item.id] = chosen ? String(chosen) : '';
      }
      setDraftAssignments(initialDrafts);
    } catch (err) {
      onToast(err.message || 'Unable to load applications.', 'error');
    } finally {
      setLoadingList(false);
    }
  }, [onToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const addFiles = (fileList) => {
    setValidationError('');
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;

    const valid = [];
    const errors = [];

    for (const file of incoming) {
      const ext = file.name.includes('.') ? file.name.split('.').pop().toLowerCase() : '';
      if (!ALLOWED_EXTENSIONS.has(ext)) {
        errors.push(`${file.name}: unsupported type (only PDF, DOCX, TXT).`);
        continue;
      }
      if (file.size === 0) {
        errors.push(`${file.name}: file is empty (0 bytes).`);
        continue;
      }
      if (file.size > MAX_SIZE_BYTES) {
        errors.push(`${file.name}: exceeds 5 MB limit.`);
        continue;
      }
      valid.push(file);
    }

    if (errors.length) {
      setValidationError(errors.join(' '));
    }

    setQueuedFiles((prev) => {
      const existingNames = new Set(prev.map((f) => `${f.name}:${f.size}`));
      const uniqueNew = valid.filter((f) => !existingNames.has(`${f.name}:${f.size}`));
      return [...prev, ...uniqueNew];
    });
  };

  const handleUpload = async () => {
    setValidationError('');
    if (intakeMode === 'job' && !selectedJobId) {
      setValidationError('Select an active job opening before uploading resumes.');
      return;
    }
    if (queuedFiles.length === 0) {
      setValidationError('Choose or drop at least one resume file first.');
      return;
    }

    const formData = new FormData();
    if (intakeMode === 'job') {
      formData.append('job_id', selectedJobId);
    }
    queuedFiles.forEach((file) => formData.append('files', file));

    setUploading(true);
    setUploadProgress(0);
    try {
      const endpoint =
        intakeMode === 'job' ? '/api/applications/upload' : '/api/intake/smart-upload';
      const response = await apiUpload(endpoint, formData, (pct) => {
        setUploadProgress(pct);
      });
      setUploadProgress(100);
      if (intakeMode === 'job') {
        setUploadResults(response);
        setSmartResults(null);
        onToast(`Processed ${response.results?.length || 0} file(s) for ${response.job_code}.`);
      } else {
        setSmartResults(response);
        setUploadResults(null);
        const screenedCount = (response.results || []).filter((r) => r.status === 'screened').length;
        const pendingCount = (response.results || []).filter(
          (r) => r.status === 'pending_assignment'
        ).length;
        onToast(
          `Smart intake: ${screenedCount} explicit match(es) screened, ${pendingCount} queued for review.`
        );
      }
      setQueuedFiles([]);
      await loadData();
    } catch (err) {
      setValidationError(err.message || 'Upload failed.');
      onToast(err.message || 'Upload failed.', 'error');
    } finally {
      setUploading(false);
    }
  };

  const handleAssignmentChange = async (intakeId, newJobId) => {
    setDraftAssignments((prev) => ({ ...prev, [intakeId]: newJobId }));
    try {
      await apiRequest(`/api/intake/${intakeId}/assignment`, {
        method: 'PATCH',
        body: { job_id: newJobId ? Number(newJobId) : null },
      });
    } catch (err) {
      onToast(err.message || 'Unable to save draft assignment.', 'error');
    }
  };

  const handleConfirmSingle = async (item) => {
    const chosenJobId = draftAssignments[item.id];
    if (!chosenJobId) {
      onToast('Select an active job opening before confirming.', 'error');
      return;
    }
    setConfirmingId(item.id);
    try {
      const res = await apiRequest(`/api/intake/${item.id}/confirm`, {
        method: 'POST',
        body: { job_id: Number(chosenJobId) },
      });
      if (res.status === 'duplicate') {
        onToast(res.message, 'error');
      } else {
        onToast(`${res.intake_code} assigned to ${res.job_code} and screened: ${res.decision}.`);
      }
      await loadData();
    } catch (err) {
      onToast(err.message || 'Failed to confirm assignment.', 'error');
    } finally {
      setConfirmingId(null);
    }
  };

  const assignablePending = intakeData.pending.filter((item) => Boolean(draftAssignments[item.id]));

  const handleBulkConfirm = async () => {
    if (assignablePending.length === 0) {
      onToast('Assign a job opening to at least one pending item first.', 'error');
      return;
    }
    setBulkConfirming(true);
    try {
      const payload = {
        items: assignablePending.map((item) => ({
          intake_id: item.id,
          job_id: Number(draftAssignments[item.id]),
        })),
      };
      const res = await apiRequest('/api/intake/bulk-confirm', {
        method: 'POST',
        body: payload,
      });
      const screened = (res.results || []).filter((r) => r.status === 'screened').length;
      const dups = (res.results || []).filter((r) => r.status === 'duplicate').length;
      onToast(`Bulk confirmed: ${screened} screened${dups ? `, ${dups} duplicate(s) blocked` : ''}.`);
      await loadData();
    } catch (err) {
      onToast(err.message || 'Bulk confirmation failed.', 'error');
    } finally {
      setBulkConfirming(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Resume Intake"
        description="Import resumes into a specific opening or use smart bulk intake across active roles."
        actions={
          intakeData.pending_count > 0 ? (
            <Badge variant="preview">{intakeData.pending_count} pending assignment</Badge>
          ) : null
        }
      />

      <div className="card" style={{ display: 'grid', gap: '16px' }}>
        <div className="intake-mode-bar">
          <div className="intake-mode-meta">
            <div className="segmented intake-segmented" role="tablist" aria-label="Resume upload mode">
              <button
                type="button"
                role="tab"
                aria-selected={intakeMode === 'job'}
                className={intakeMode === 'job' ? 'active' : ''}
                onClick={() => {
                  setIntakeMode('job');
                  setValidationError('');
                }}
              >
                Job-specific upload
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={intakeMode === 'smart'}
                className={intakeMode === 'smart' ? 'active' : ''}
                onClick={() => {
                  setIntakeMode('smart');
                  setValidationError('');
                }}
              >
                Smart bulk upload
              </button>
            </div>
            <div className="subtle">
              {intakeMode === 'job'
                ? 'Upload one or multiple resumes directly to a selected active job opening.'
                : 'Upload mixed-role resumes without preselecting a job. Only unambiguous explicit role declarations auto-screen; all others wait for recruiter confirmation.'}
            </div>
          </div>

          <div className="intake-job-slot">
            {intakeMode === 'job' && (
              <div className="form-field">
                <label htmlFor="upload-job-select">Target active job opening</label>
                <CustomSelect
                  id="upload-job-select"
                  ariaLabel="Target active job opening"
                  value={selectedJobId}
                  onChange={(val) => setSelectedJobId(val)}
                  disabled={uploading || activeJobs.length === 0}
                  fullWidth
                  placeholder="No active jobs available"
                  options={activeJobs.map((job) => ({
                    value: String(job.id),
                    label: `${job.job_code} — ${job.title}`,
                    sublabel: `v${job.current_version} · Threshold ${job.active_criteria?.screening_threshold}/100`,
                  }))}
                />
              </div>
            )}
          </div>
        </div>

        <div
          className={`dropzone${dragActive ? ' drag-active' : ''}`}
          role="button"
          tabIndex={0}
          aria-label="Drop resume files or browse to upload"
          onClick={() => fileInputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            addFiles(e.dataTransfer.files);
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            multiple
            hidden
            onChange={(e) => {
              addFiles(e.target.files);
              e.target.value = '';
            }}
          />
          <div className="empty-icon" style={{ margin: '0 auto 10px' }}>
            <Icon name="upload" />
          </div>
          <div style={{ fontWeight: 600, fontSize: '14.5px' }}>
            {intakeMode === 'job'
              ? 'Drag and drop resumes for the selected job, or click to browse'
              : 'Drag and drop mixed-role resumes for smart intake, or click to browse'}
          </div>
          <div className="subtle" style={{ marginTop: '4px' }}>
            Single or bulk upload · PDF, DOCX, TXT up to 5 MB · Local deterministic extraction
          </div>
        </div>

        {validationError && (
          <div className="form-error-banner" role="alert">
            {validationError}
          </div>
        )}

        {queuedFiles.length > 0 && (
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <b style={{ fontSize: '13px' }}>{queuedFiles.length} file(s) ready</b>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={uploading}
                  onClick={() => setQueuedFiles([])}
                >
                  Clear queue
                </button>
                <button
                  type="button"
                  className="primary"
                  disabled={uploading || (intakeMode === 'job' && !selectedJobId)}
                  onClick={handleUpload}
                >
                  <Icon name="upload" />
                  {uploading
                    ? `Processing (${uploadProgress}%)...`
                    : intakeMode === 'job'
                    ? 'Upload & screen'
                    : 'Run smart intake'}
                </button>
              </div>
            </div>

            {uploading && (
              <div className="progress-track" aria-label="Upload progress">
                <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
              </div>
            )}

            <input
              ref={replaceInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              hidden
              onChange={(e) => {
                const replacement = e.target.files?.[0];
                if (replacement && replaceIndex !== null) {
                  setQueuedFiles((prev) =>
                    prev.map((f, i) => (i === replaceIndex ? replacement : f))
                  );
                }
                setReplaceIndex(null);
                e.target.value = '';
              }}
            />
            <div className="upload-queue">
              {queuedFiles.map((file, idx) => (
                <div className="upload-item" key={`${file.name}-${idx}`}>
                  <div>
                    <b>{file.name}</b>{' '}
                    <span className="subtle">({formatBytes(file.size)})</span>
                  </div>
                  <div style={{ display: 'flex', gap: '6px' }}>
                    <button
                      type="button"
                      className="ghost-btn"
                      disabled={uploading}
                      onClick={() => {
                        setReplaceIndex(idx);
                        replaceInputRef.current?.click();
                      }}
                    >
                      Replace
                    </button>
                    <button
                      type="button"
                      className="ghost-btn"
                      disabled={uploading}
                      aria-label={`Remove ${file.name}`}
                      onClick={() =>
                        setQueuedFiles((prev) => prev.filter((_, i) => i !== idx))
                      }
                    >
                      <Icon name="close" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {uploadResults && (
          <div className="section-divider">
            <div className="cardhead" style={{ marginBottom: '10px' }}>
              <div>
                <h3 style={{ margin: 0, fontSize: '14.5px' }}>
                  Processing results · {uploadResults.job_code} ({uploadResults.job_title})
                </h3>
                <div className="subtle">Evaluated against criteria v{uploadResults.criteria_version}</div>
              </div>
              <button
                type="button"
                className="ghost-btn"
                onClick={() => setUploadResults(null)}
              >
                Dismiss
              </button>
            </div>
            <div className="upload-queue" style={{ marginTop: 0 }}>
              {(uploadResults.results || []).map((res, idx) => (
                <div className="upload-item" key={idx} style={{ alignItems: 'flex-start' }}>
                  <div style={{ display: 'grid', gap: '4px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <b>{res.filename}</b>
                      {res.status === 'processed' ? (
                        <>
                          <span className={`status ${res.decision_type}`}>{res.decision}</span>
                          <span className="subtle">
                            {res.candidate_code} · Conf: {res.parsing_confidence.toFixed(2)}
                            {res.score !== null && res.score !== undefined ? ` · Score: ${res.score}/100` : ''}
                          </span>
                        </>
                      ) : res.status === 'duplicate' ? (
                        <span className="status wait">Duplicate</span>
                      ) : (
                        <span className="status reject">Validation error</span>
                      )}
                    </div>
                    <div className="subtle">
                      {res.status === 'processed' ? res.explanation : res.message}
                    </div>
                  </div>

                  {res.application_id && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() =>
                        navigate(
                          res.decision === 'Manual review'
                            ? '/manual-review'
                            : `/candidates/${res.application_id}`
                        )
                      }
                    >
                      {res.decision === 'Manual review' ? 'Open review' : 'Inspect'}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {smartResults && (
          <div className="section-divider">
            <div className="cardhead" style={{ marginBottom: '10px' }}>
              <div>
                <h3 style={{ margin: 0, fontSize: '14.5px' }}>
                  Smart bulk intake batch ({smartResults.batch_id})
                </h3>
                <div className="subtle">
                  Explicit matches were screened immediately; suggested and uncertain items are staged below
                </div>
              </div>
              <button
                type="button"
                className="ghost-btn"
                onClick={() => setSmartResults(null)}
              >
                Dismiss
              </button>
            </div>
            <div className="upload-queue" style={{ marginTop: 0 }}>
              {(smartResults.results || []).map((res, idx) => (
                <div className="upload-item" key={idx} style={{ alignItems: 'flex-start' }}>
                  <div style={{ display: 'grid', gap: '4px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <b>{res.filename}</b>
                      <span className={`status ${assignmentStatusClass(res.assignment_status)}`}>
                        {res.assignment_status || res.status}
                      </span>
                      {res.status === 'screened' && (
                        <span className="subtle">
                          {res.job_code} · {res.decision}
                          {res.score !== null && res.score !== undefined ? ` (${res.score}/100)` : ''}
                        </span>
                      )}
                    </div>
                    <div className="subtle">
                      {res.evidence || res.message || `Screened as ${res.decision} (${res.application_code})`}
                    </div>
                  </div>
                  {res.application_id && (
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => navigate(`/candidates/${res.application_id}`)}
                    >
                      Inspect
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Persistent Smart Intake Assignment Review Queue */}
      <div className="card data-card">
        <div className="cardhead">
          <div>
            <h2>Assignment Review</h2>
            <div className="subtle">
              Persistent staging queue for resumes without unambiguous explicit role intent ·
              Role-match confidence is kept separate from parsing confidence
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <Badge variant={intakeData.pending_count > 0 ? 'preview' : 'baseline'}>
              {intakeData.pending_count} pending
            </Badge>
            {assignablePending.length > 0 && (
              <button
                type="button"
                className="primary"
                disabled={bulkConfirming}
                onClick={handleBulkConfirm}
              >
                <Icon name="check" />
                {bulkConfirming
                  ? 'Confirming...'
                  : `Bulk confirm (${assignablePending.length})`}
              </button>
            )}
          </div>
        </div>

        {intakeData.pending.length === 0 ? (
          <div style={{ padding: '0 20px 18px', fontSize: '13px', color: 'var(--muted)' }}>
            No pending role assignments. Resumes uploaded in Smart bulk mode without a clear explicit role appear here and persist across restarts.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>File / Candidate</th>
                  <th>Match evidence</th>
                  <th>Status</th>
                  <th>Confidence</th>
                  <th>Assign job</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {intakeData.pending.map((item) => (
                  <tr key={item.id}>
                    <td style={{ whiteSpace: 'normal', minWidth: '140px', maxWidth: '190px' }}>
                      <b>{item.original_filename}</b>
                      <div className="subtle" style={{ fontSize: '11px' }}>
                        {item.intake_code} · {item.extracted_name}
                      </div>
                      {item.declared_role && (
                        <div className="subtle" style={{ fontSize: '11px' }}>
                          Declared: {item.declared_role}
                        </div>
                      )}
                    </td>
                    <td style={{ whiteSpace: 'normal', minWidth: '160px', maxWidth: '240px' }}>
                      <div style={{ fontWeight: 550, fontSize: '12.5px' }}>
                        {item.suggested_job_label || 'No automatic suggestion'}
                      </div>
                      <div className="subtle" style={{ fontSize: '11.5px', marginTop: '2px' }}>
                        {item.role_match_evidence}
                      </div>
                    </td>
                    <td>
                      <span className={`status ${assignmentStatusClass(item.assignment_status)}`}>
                        {item.assignment_status}
                      </span>
                    </td>
                    <td>
                      <div>Parse: {item.parsing_confidence.toFixed(2)}</div>
                      <div className="subtle" style={{ fontSize: '11px' }}>
                        Role: {item.role_match_confidence.toFixed(2)}
                      </div>
                    </td>
                    <td>
                      <CustomSelect
                        size="sm"
                        ariaLabel={`Assign job for ${item.original_filename}`}
                        value={draftAssignments[item.id] || ''}
                        onChange={(val) => handleAssignmentChange(item.id, val)}
                        placeholder="Select job..."
                        options={[
                          { value: '', label: 'Select job...' },
                          ...activeJobs.map((job) => ({
                            value: String(job.id),
                            label: `${job.job_code} — ${job.title}`,
                          })),
                        ]}
                      />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="secondary"
                        disabled={!draftAssignments[item.id] || confirmingId === item.id}
                        onClick={() => handleConfirmSingle(item)}
                      >
                        {confirmingId === item.id ? 'Screening...' : 'Confirm'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card data-card">
        <div className="cardhead">
          <div>
            <h2>Submitted applications</h2>
            <div className="subtle">Persistent database records · click any row to inspect full profile</div>
          </div>
          <Badge variant="live">{applications.length} total</Badge>
        </div>
        {loadingList ? (
          <div style={{ padding: '20px', display: 'grid', gap: '10px' }}>
            <Skeleton height={28} />
            <Skeleton height={28} />
          </div>
        ) : applications.length === 0 ? (
          <EmptyState
            icon="file"
            title="No applications uploaded yet"
            description="Upload a synthetic PDF, DOCX, or TXT resume above to run deterministic parsing and screening."
          />
        ) : (
          <>
            <CandidateTable
              candidates={applications.slice((appsPage - 1) * 20, appsPage * 20)}
              showCriteriaVersion
              onSelectCandidate={(c) => navigate(`/candidates/${c.id}`)}
            />
            <Pagination
              page={appsPage}
              pageSize={20}
              total={applications.length}
              itemLabel="application"
              onPageChange={setAppsPage}
            />
          </>
        )}
      </div>
    </>
  );
}
