/**
 * Applications & candidate ranking list page.
 * Supports status tabs, job filters, deterministic score/rank sorting, 20-record pagination, and CSV export.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiDownloadBlob, apiRequest } from '../api/client';
import { APPLICATION_STATUS_FILTERS } from '../data/demoData';
import CandidateTable from '../components/CandidateTable';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import Pagination from '../components/ui/Pagination';
import { Skeleton } from '../components/ui/Skeleton';

export default function CandidatesPage({
  filter,
  onFilterChange,
  search,
  onSearchChange,
  focusSearchTrigger,
  onToast,
}) {
  const navigate = useNavigate();
  const searchInputRef = useRef(null);

  const [jobs, setJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState('all');
  const [sortBy, setSortBy] = useState('date');
  const [sortDir, setSortDir] = useState('desc');
  const [page, setPage] = useState(1);

  const [data, setData] = useState({
    items: [],
    total: 0,
    unique_candidates: 0,
    page: 1,
    total_pages: 1,
    status_counts: {},
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    if (focusSearchTrigger > 0 && searchInputRef.current) {
      searchInputRef.current.focus();
    }
  }, [focusSearchTrigger]);

  useEffect(() => {
    apiRequest('/api/jobs')
      .then((res) => setJobs(res.jobs || []))
      .catch(() => {});
  }, []);

  const buildQueryString = useCallback(
    (includePaging = true) => {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      if (filter && filter !== 'All Applications') params.set('status', filter);
      if (selectedJobId !== 'all') params.set('job_id', selectedJobId);
      params.set('sort_by', sortBy);
      params.set('sort_dir', sortDir);
      if (includePaging) {
        params.set('page', String(page));
        params.set('page_size', '20');
      }
      return params.toString();
    },
    [search, filter, selectedJobId, sortBy, sortDir, page]
  );

  const fetchCandidates = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest(`/api/candidates?${buildQueryString(true)}`);
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load candidates.');
    } finally {
      setLoading(false);
    }
  }, [buildQueryString]);

  useEffect(() => {
    const timer = setTimeout(fetchCandidates, search ? 180 : 0);
    return () => clearTimeout(timer);
  }, [fetchCandidates, search]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      await apiDownloadBlob(`/api/candidates/export?${buildQueryString(false)}`, 'hiresense_candidates.csv');
      onToast?.('Exported candidates CSV.');
    } catch (err) {
      onToast?.(err.message || 'CSV export failed.', 'error');
    } finally {
      setExporting(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Candidates & Applications"
        description="Search, rank within jobs, export CSV, and inspect explainable screening profiles."
        actions={
          <>
            <button
              type="button"
              className="secondary"
              disabled={exporting || data.total === 0}
              onClick={handleExportCsv}
            >
              <Icon name="download" /> {exporting ? 'Exporting...' : 'Export CSV'}
            </button>
            <button
              type="button"
              className="primary"
              onClick={() => navigate('/resume-intake')}
            >
              <Icon name="plus" /> Import Resumes
            </button>
          </>
        }
      />

      <div className="card" style={{ display: 'grid', gap: '12px' }}>
        <div className="toolbar">
          <div className="tabbar" role="group" aria-label="Filter applications by status">
            {APPLICATION_STATUS_FILTERS.map((tab) => {
              const count = data.status_counts?.[tab];
              return (
                <button
                  key={tab}
                  type="button"
                  className={`tab${filter === tab ? ' active' : ''}`}
                  onClick={() => {
                    onFilterChange(tab);
                    setPage(1);
                  }}
                >
                  {tab}
                  {count !== undefined ? ` (${count})` : ''}
                </button>
              );
            })}
          </div>

          <div className="toolbar-controls">
            <div className="search-wrap">
              <Icon name="search" />
              <input
                ref={searchInputRef}
                id="candidateSearch"
                className="query"
                placeholder="Search name, ID or job"
                value={search}
                onChange={(e) => {
                  onSearchChange(e.target.value);
                  setPage(1);
                }}
              />
            </div>

            <CustomSelect
              ariaLabel="Filter by job opening"
              value={selectedJobId}
              onChange={(val) => {
                setSelectedJobId(val);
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

            <CustomSelect
              ariaLabel="Sort applications"
              value={`${sortBy}:${sortDir}`}
              onChange={(val) => {
                const [by, dir] = val.split(':');
                setSortBy(by);
                setSortDir(dir);
                setPage(1);
              }}
              options={[
                { value: 'date:desc', label: 'Newest first' },
                { value: 'date:asc', label: 'Oldest first' },
                { value: 'score:desc', label: 'Highest score' },
                { value: 'score:asc', label: 'Lowest score' },
                { value: 'rank:asc', label: 'Job rank (#1 first)' },
              ]}
            />
          </div>
        </div>
      </div>

      <div className="card data-card">
        {loading ? (
          <div style={{ padding: '20px', display: 'grid', gap: '10px' }}>
            <Skeleton height={30} />
            <Skeleton height={30} />
            <Skeleton height={30} />
          </div>
        ) : error ? (
          <EmptyState
            icon="alert"
            title="Unable to load applications"
            description={error}
            action={
              <button type="button" className="secondary" onClick={fetchCandidates}>
                Retry
              </button>
            }
          />
        ) : data.items.length === 0 ? (
          <EmptyState
            icon="users"
            title="No matching applications"
            description="Adjust your filters or import resumes on the Resume Intake page."
            action={
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  onFilterChange('All Applications');
                  onSearchChange('');
                  setSelectedJobId('all');
                  setPage(1);
                }}
              >
                Reset filters
              </button>
            }
          />
        ) : (
          <>
            <CandidateTable
              candidates={data.items}
              showRank
              showCriteriaVersion
              onSelectCandidate={(c) => navigate(`/candidates/${c.id}`)}
            />
            <Pagination
              page={data.page}
              pageSize={20}
              total={data.total}
              itemLabel="application"
              extraSummary={`${data.unique_candidates ?? data.total} unique candidate(s)`}
              onPageChange={setPage}
            />
          </>
        )}
      </div>
    </>
  );
}
