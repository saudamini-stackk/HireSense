/**
 * Recruiter Settings page displaying active authenticated account details
 * and persistent recurring fairness maintenance schedule configuration.
 */

import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import Badge from '../components/ui/Badge';
import CustomSelect from '../components/ui/CustomSelect';
import { Skeleton } from '../components/ui/Skeleton';
import { formatLocalDateTime } from '../utils/dateTime';

const formatDateTime = (isoString) =>
  formatLocalDateTime(isoString, { fallback: 'Not yet executed' });

export default function SettingsPage({ onToast }) {
  const { user } = useAuth();
  const location = useLocation();
  const isProfileFocus = new URLSearchParams(location.search).get('section') === 'profile';
  const [schedule, setSchedule] = useState(null);
  const [dimensions, setDimensions] = useState([]);
  const [enabled, setEnabled] = useState(true);
  const [frequency, setFrequency] = useState('weekly');
  const [dimension, setDimension] = useState('university_tier');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [runningNow, setRunningNow] = useState(false);

  const loadSettings = async () => {
    setLoading(true);
    try {
      const [sched, dims] = await Promise.all([
        apiRequest('/api/fairness/schedule'),
        apiRequest('/api/fairness/dimensions'),
      ]);
      setSchedule(sched);
      setEnabled(sched.enabled);
      setFrequency(sched.frequency);
      setDimension(sched.dimension);
      setDimensions(dims.dimensions || []);
    } catch (err) {
      onToast?.(err.message || 'Unable to load settings.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleSave = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      const updated = await apiRequest('/api/fairness/schedule', {
        method: 'PUT',
        body: { enabled, frequency, dimension },
      });
      setSchedule(updated);
      onToast?.('Fairness audit schedule saved.');
    } catch (err) {
      onToast?.(err.message || 'Could not update schedule.', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleRunNow = async () => {
    setRunningNow(true);
    try {
      const res = await apiRequest('/api/fairness/schedule/run-now', { method: 'POST' });
      setSchedule(res.schedule);
      if (res.result?.status === 'skipped_duplicate') {
        onToast?.('Scheduled audit skipped (ran less than 60 seconds ago).');
      } else {
        onToast?.(
          `Scheduled maintenance completed: ${res.result?.runs_created ?? 0} job audit(s) executed.`
        );
      }
    } catch (err) {
      onToast?.(err.message || 'Scheduled audit execution failed.', 'error');
    } finally {
      setRunningNow(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Settings"
        description="Manage recruiter profile information and recurring fairness audit schedules."
      />

      <div className="panelgrid" style={{ alignItems: 'start' }}>
        <div
          id="profile"
          className={`card${isProfileFocus ? ' card-highlighted' : ''}`}
          style={{ display: 'grid', gap: '10px', alignContent: 'start' }}
        >
          <div className="cardhead">
            <h2>Authenticated recruiter profile</h2>
            <Badge variant="live">Active session</Badge>
          </div>
          <div className="audit-line">
            <span className="subtle">Full name</span>
            <b>{user?.full_name || 'Recruiter'}</b>
          </div>
          <div className="audit-line">
            <span className="subtle">Work email</span>
            <b>{user?.email || 'recruiter@example.com'}</b>
          </div>
          <div className="audit-line">
            <span className="subtle">Role</span>
            <b>{user?.role || 'Lead Recruiter'}</b>
          </div>
        </div>

        <div className="card" style={{ display: 'grid', gap: '14px' }}>
          <div className="cardhead">
            <div>
              <h2>Scheduled fairness maintenance</h2>
              <div className="subtle">Persistent SQLite schedule for recurring parity checks</div>
            </div>
            <Badge variant={enabled ? 'live' : 'baseline'}>
              {enabled ? 'Enabled' : 'Disabled'}
            </Badge>
          </div>

          {loading ? (
            <Skeleton height={150} />
          ) : (
            <form onSubmit={handleSave} style={{ display: 'grid', gap: '12px' }}>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                />
                Enable recurring fairness audits
              </label>

              <div className="form-grid-2">
                <div className="form-field">
                  <label htmlFor="sched-freq">Audit frequency</label>
                  <CustomSelect
                    id="sched-freq"
                    ariaLabel="Audit frequency"
                    fullWidth
                    value={frequency}
                    onChange={(val) => setFrequency(val)}
                    options={[
                      { value: 'daily', label: 'Daily' },
                      { value: 'weekly', label: 'Weekly (Default)' },
                      { value: 'monthly', label: 'Monthly' },
                    ]}
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="sched-dim">Audit dimension</label>
                  <CustomSelect
                    id="sched-dim"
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
              </div>

              <div className="policy-note" style={{ display: 'grid', gap: '4px' }}>
                <div>
                  Last run: <b>{formatDateTime(schedule?.last_run_at)}</b> · Status:{' '}
                  <b>{schedule?.last_run_status || 'Idle'}</b>
                </div>
                <div>
                  Next scheduled run:{' '}
                  <b>{enabled ? formatDateTime(schedule?.next_run_at) : 'Scheduling disabled'}</b>
                </div>
                <div style={{ marginTop: '4px' }}>{schedule?.offline_limitation}</div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', gap: '10px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="secondary"
                  disabled={runningNow}
                  onClick={handleRunNow}
                >
                  <Icon name="clock" />
                  {runningNow ? 'Running cycle...' : 'Run scheduled cycle now'}
                </button>
                <button type="submit" className="primary" disabled={saving}>
                  {saving ? 'Saving...' : 'Save schedule'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </>
  );
}
