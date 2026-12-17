/**
 * System Quality & White-Box Verification Dashboard.
 * Presents live Pytest execution results, module statement/branch coverage with search/sort/pagination,
 * an interactive Control Flow Graph with cyclomatic complexity and feasible basis paths,
 * and database-backed resume parsing reliability disclosures.
 */

import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '../api/client';
import Icon from '../components/Icon';
import PageHeader from '../components/PageHeader';
import ChartCard from '../components/charts/ChartCard';
import ControlFlowGraph from '../components/quality/ControlFlowGraph';
import Badge from '../components/ui/Badge';
import Button from '../components/ui/Button';
import CustomSelect from '../components/ui/CustomSelect';
import EmptyState from '../components/ui/EmptyState';
import Pagination from '../components/ui/Pagination';
import { KpiSkeletonGrid } from '../components/ui/Skeleton';
import { formatLocalDateTime } from '../utils/dateTime';

const TABS = [
  { key: 'overview', label: 'Overview' },
  { key: 'whitebox', label: 'White-box analysis' },
  { key: 'cases', label: 'Test cases' },
  { key: 'parsing', label: 'Parsing reliability' },
];

const SILENT_FAILURE_TESTS = [
  {
    name: 'test_parse_empty_and_corrupted_resumes_never_silent_fail',
    label: 'Empty, binary-corrupted & broken PDF/DOCX extraction',
  },
  {
    name: 'test_unreadable_pdf_upload_routed_to_manual_review_not_rejected',
    label: 'Scanned/image-only PDF upload routed to Manual review',
  },
  {
    name: 'test_parsing_failure_routes_to_manual_review',
    label: 'Failed resume parse bypasses automated rejection',
  },
  {
    name: 'test_low_confidence_routes_to_manual_review_before_rejection',
    label: 'Confidence < 0.60 routes to Manual review before skill checks',
  },
];

const formatDateTime = (iso) => formatLocalDateTime(iso, { fallback: 'Not Yet Tested' });

function shortModuleName(path) {
  return path.replace(/^app\//, '');
}

function effectiveBranchPct(mod) {
  if (!mod || !mod.branches) return null;
  return mod.branch_pct;
}

function isModuleFullyCovered(mod) {
  const stmtFull = Number(mod.statement_pct) >= 100;
  const brFull = mod.branches === 0 || Number(mod.branch_pct) >= 100;
  return stmtFull && brFull;
}

function isModuleUncovered(mod) {
  return Number(mod.statement_pct) === 0;
}

function CoverageTooltip({ active, payload, label }) {
  if (!active || !payload || !payload.length) return null;
  const row = payload[0]?.payload;
  if (!row) return null;
  const branchText =
    row.branches === 0 || row.branch_pct === null
      ? 'N/A (0 branches)'
      : `${Number(row.branch_pct).toFixed(1)}% (${row.covered_branches}/${row.branches})`;

  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-title">{row.module}</div>
      <div className="chart-tooltip-row">
        <span>Statement coverage</span>
        <b>
          {Number(row.statement_pct).toFixed(1)}% ({row.covered_statements}/{row.statements})
        </b>
      </div>
      <div className="chart-tooltip-row">
        <span>Branch coverage</span>
        <b>{branchText}</b>
      </div>
    </div>
  );
}

export default function SystemQualityPage({ onToast }) {
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('overview');

  // Overview module table controls
  const [modSearch, setModSearch] = useState('');
  const [modCoverageFilter, setModCoverageFilter] = useState('all');
  const [modSort, setModSort] = useState('default');
  const [modPage, setModPage] = useState(1);
  const [modPageSize, setModPageSize] = useState(10);
  const [expandedModule, setExpandedModule] = useState(null);
  const [showAllRefsFor, setShowAllRefsFor] = useState({});

  // White-box CFG & path cards state
  const [selectedPathId, setSelectedPathId] = useState(null);
  const [pathPage, setPathPage] = useState(1);

  // Test cases table controls
  const [search, setSearch] = useState('');
  const [moduleFilter, setModuleFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [testPage, setTestPage] = useState(1);
  const [testPageSize, setTestPageSize] = useState(10);
  const [expandedTestId, setExpandedTestId] = useState(null);

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await apiRequest('/api/quality/report');
      setReport(data);
    } catch (err) {
      setError(err.message || 'Unable to load System Quality data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const handleTabChange = (nextTab) => {
    setTab(nextTab);
    window.scrollTo({ top: 0, behavior: 'auto' });
  };

  const handleRunTests = async () => {
    setRunning(true);
    setError('');
    try {
      const data = await apiRequest('/api/quality/run-tests', { method: 'POST' });
      setReport(data);
      const s = data.summary || {};
      onToast?.(
        `Suite finished: ${s.passed || 0}/${s.total_tests || 0} passed (${s.branch_coverage_pct ?? 0}% overall branch coverage).`
      );
    } catch (err) {
      setError(err.message || 'Automated test execution failed.');
      onToast?.(err.message || 'Automated test execution failed.', 'error');
    } finally {
      setRunning(false);
    }
  };

  const hasExecutedReport = report && report.status !== 'not_tested';
  const summary = report?.summary || {};
  const cfg = report?.cfg || null;
  const paths = report?.independent_paths || [];
  const parsing = report?.parsing_reliability || {};
  const testCases = report?.test_cases || [];
  const modules = report?.module_coverage || [];

  // Module coverage chart uses complete unfiltered dataset
  const coverageChartData = useMemo(
    () =>
      modules.slice(0, 12).map((m) => ({
        ...m,
        branch_pct_chart: m.branches === 0 || m.branch_pct === null ? 0 : m.branch_pct,
        shortName: shortModuleName(m.module)
          .replace(/^services\//, 'svc/')
          .replace(/^routers\//, 'rtr/')
          .replace(/^schemas\//, 'sch/')
          .replace(/^models\//, 'mdl/')
          .replace(/\.py$/, ''),
      })),
    [modules]
  );

  // Module table filtering and sorting before pagination
  const filteredModules = useMemo(() => {
    const q = modSearch.trim().toLowerCase();
    const list = modules.filter((m) => {
      if (modCoverageFilter === 'full' && !isModuleFullyCovered(m)) return false;
      if (modCoverageFilter === 'partial' && (isModuleFullyCovered(m) || isModuleUncovered(m))) {
        return false;
      }
      if (modCoverageFilter === 'uncovered' && !isModuleUncovered(m)) return false;
      if (!q) return true;
      return m.module.toLowerCase().includes(q);
    });

    if (modSort === 'default') return list;

    return [...list].sort((a, b) => {
      if (modSort === 'name:asc') return a.module.localeCompare(b.module);
      if (modSort === 'name:desc') return b.module.localeCompare(a.module);
      if (modSort === 'stmt:desc') return Number(b.statement_pct) - Number(a.statement_pct);
      if (modSort === 'stmt:asc') return Number(a.statement_pct) - Number(b.statement_pct);
      if (modSort === 'branch:desc') {
        return (effectiveBranchPct(b) ?? -1) - (effectiveBranchPct(a) ?? -1);
      }
      if (modSort === 'branch:asc') {
        return (effectiveBranchPct(a) ?? 101) - (effectiveBranchPct(b) ?? 101);
      }
      return 0;
    });
  }, [modules, modSearch, modCoverageFilter, modSort]);

  useEffect(() => {
    setModPage(1);
    setExpandedModule(null);
  }, [modSearch, modCoverageFilter, modSort, modPageSize]);

  const pagedModules = useMemo(() => {
    const start = (modPage - 1) * modPageSize;
    return filteredModules.slice(start, start + modPageSize);
  }, [filteredModules, modPage, modPageSize]);

  const activePath = useMemo(
    () => paths.find((p) => p.path_id === selectedPathId) || null,
    [paths, selectedPathId]
  );

  const pagedPaths = useMemo(() => {
    const start = (pathPage - 1) * 6;
    return paths.slice(start, start + 6);
  }, [paths, pathPage]);

  const moduleOptions = useMemo(() => {
    const unique = Array.from(new Set(testCases.map((t) => t.module)));
    return [{ value: 'all', label: 'All modules' }, ...unique.map((m) => ({ value: m, label: m }))];
  }, [testCases]);

  const filteredTests = useMemo(() => {
    const q = search.trim().toLowerCase();
    return testCases.filter((tc) => {
      if (moduleFilter !== 'all' && tc.module !== moduleFilter) return false;
      if (statusFilter !== 'all' && tc.status !== statusFilter) return false;
      if (!q) return true;
      return (
        tc.test_id.toLowerCase().includes(q) ||
        tc.scenario.toLowerCase().includes(q) ||
        tc.expected_result.toLowerCase().includes(q) ||
        tc.name.toLowerCase().includes(q) ||
        tc.module.toLowerCase().includes(q)
      );
    });
  }, [testCases, moduleFilter, statusFilter, search]);

  useEffect(() => {
    setTestPage(1);
    setExpandedTestId(null);
  }, [search, moduleFilter, statusFilter, testPageSize]);

  const pagedTests = useMemo(() => {
    const start = (testPage - 1) * testPageSize;
    return filteredTests.slice(start, start + testPageSize);
  }, [filteredTests, testPage, testPageSize]);

  const testsByName = useMemo(() => {
    const map = {};
    testCases.forEach((tc) => {
      map[tc.name] = tc;
    });
    return map;
  }, [testCases]);

  return (
    <>
      <PageHeader
        title="System Quality"
        description="Automated white-box verification, CFG cyclomatic complexity, branch coverage, and parsing reliability."
        actions={
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <Badge variant={hasExecutedReport ? (report.status === 'passed' ? 'live' : 'warn') : 'neutral'}>
              {running
                ? 'Running pytest & coverage...'
                : hasExecutedReport
                ? `${summary.passed}/${summary.total_tests} tests passing`
                : 'Not Yet Tested'}
            </Badge>
            <Button variant="primary" loading={running} onClick={handleRunTests}>
              <Icon name="check" />
              {running ? 'Running suite...' : 'Run Tests'}
            </Button>
          </div>
        }
      />

      {/* Sticky prominent tab navigation positioned directly beneath heading and above KPIs */}
      <div className="sq-sticky-tabs">
        <div className="tabbar sq-tabbar" role="tablist" aria-label="System quality analysis tabs">
          {TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={tab === t.key}
              className={`tab${tab === t.key ? ' active' : ''}`}
              onClick={() => handleTabChange(t.key)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div
          className="card"
          style={{
            marginBottom: '14px',
            borderColor: '#e4c6c2',
            background: '#fdf4f3',
            color: '#8f2f2f',
          }}
        >
          <b>Execution notice:</b> {error}
        </div>
      )}

      {/* Compact single-row 6-card KPI strip */}
      {loading ? (
        <KpiSkeletonGrid count={6} />
      ) : (
        <div className="quality-kpis-compact">
          <div className="kpi">
            <div className="klabel">Total Automated Tests</div>
            <div className="kval" style={{ fontSize: hasExecutedReport ? '22px' : '16px' }}>
              {hasExecutedReport ? summary.total_tests : 'Not Yet Tested'}
            </div>
            <div className="ksub">
              {hasExecutedReport ? 'Isolated Pytest suite' : 'Click Run Tests'}
            </div>
          </div>

          <div className="kpi">
            <div className="klabel">Passed / Failed</div>
            <div className="kval" style={{ fontSize: hasExecutedReport ? '22px' : '16px' }}>
              {hasExecutedReport ? `${summary.passed} / ${summary.failed}` : '— / —'}
            </div>
            <div className="ksub">
              {hasExecutedReport ? `${summary.skipped || 0} skipped` : 'Awaiting test run'}
            </div>
          </div>

          <div className="kpi">
            <div className="klabel">Overall Statement Coverage</div>
            <div className="kval" style={{ fontSize: hasExecutedReport ? '22px' : '16px' }}>
              {hasExecutedReport && summary.statement_coverage_pct !== null
                ? `${summary.statement_pct ?? summary.statement_coverage_pct}%`
                : 'Not Yet Tested'}
            </div>
            <div className="ksub">
              {hasExecutedReport
                ? `${summary.covered_statements}/${summary.total_statements} statements`
                : 'Full backend app'}
            </div>
          </div>

          <div className="kpi">
            <div className="klabel">Overall Branch Coverage</div>
            <div className="kval" style={{ fontSize: hasExecutedReport ? '22px' : '16px' }}>
              {hasExecutedReport && summary.branch_coverage_pct !== null
                ? `${summary.branch_coverage_pct}%`
                : 'Not Yet Tested'}
            </div>
            <div className="ksub">
              {hasExecutedReport && summary.screening_branch_pct !== null
                ? `Core screening: ${Number(summary.screening_branch_pct).toFixed(1)}%`
                : 'Core screening target'}
            </div>
          </div>

          <div className="kpi">
            <div className="klabel">Screening Cyclomatic V(G)</div>
            <div className="kval">{cfg?.metrics?.cyclomatic_complexity ?? '—'}</div>
            <div className="ksub">
              {cfg?.metrics?.feasible_basis_paths_count ?? paths.length} feasible basis paths
            </div>
          </div>

          <div className="kpi">
            <div className="klabel">Last Execution</div>
            <div className="kval" style={{ fontSize: '13.5px', lineHeight: 1.3 }}>
              {formatDateTime(report?.executed_at)}
            </div>
            <div className="ksub">
              {hasExecutedReport
                ? `${report.duration_seconds}s · ${report.triggered_by || 'Recruiter'}`
                : 'Saved after completion'}
            </div>
          </div>
        </div>
      )}

      {/* TAB 1: OVERVIEW */}
      {tab === 'overview' && (
        <>
          {!hasExecutedReport ? (
            <div className="card" style={{ marginBottom: '16px' }}>
              <EmptyState
                icon="check"
                title="Automated test report not generated yet"
                description="Run the isolated backend Pytest + Coverage.py suite to inspect statement coverage, branch coverage, and individual test outcomes without modifying live recruitment records."
                action={
                  <Button variant="primary" loading={running} onClick={handleRunTests}>
                    <Icon name="check" />
                    {running ? 'Running suite...' : 'Run Tests'}
                  </Button>
                }
              />
            </div>
          ) : (
            <div style={{ display: 'grid', gap: '14px' }}>
              <div
                className="policy-note"
                style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px' }}
              >
                <div>
                  <b>Overall Backend vs. Core Screening Coverage:</b> All-module totals cover routers, schemas, and utilities (
                  <b>{summary.statement_coverage_pct}%</b> statements, <b>{summary.branch_coverage_pct}%</b> branches).
                </div>
                <div>
                  Core screening routine (<code>screening_engine.py</code>):{' '}
                  <b>{summary.screening_statement_pct?.toFixed(1)}%</b> statements ·{' '}
                  <b>{summary.screening_branch_pct?.toFixed(1)}%</b> branches.
                </div>
              </div>

              <ChartCard
                title="Module-wise statement & branch coverage"
                subtitle="Computed across the complete Coverage.py dataset (modules with zero branches report N/A in table)"
              >
                <div className="chart-box" style={{ height: '250px' }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={coverageChartData} margin={{ top: 10, right: 18, left: 26, bottom: 28 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e7e3dc" />
                      <XAxis
                        dataKey="shortName"
                        interval={0}
                        angle={-24}
                        textAnchor="end"
                        height={62}
                        axisLine={false}
                        tickLine={false}
                        tick={{ fill: '#5c5852', fontSize: 10.5 }}
                      />
                      <YAxis domain={[0, 100]} unit="%" axisLine={false} tickLine={false} tick={{ fontSize: 11 }} />
                      <Tooltip content={<CoverageTooltip />} />
                      <Legend verticalAlign="top" height={28} wrapperStyle={{ fontSize: '12px' }} />
                      <Bar dataKey="statement_pct" name="Statement %" fill="#151515" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="branch_pct_chart" name="Branch %" fill="#8c887f" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartCard>

              <div className="card data-card">
                <div className="cardhead" style={{ flexWrap: 'wrap', gap: '12px' }}>
                  <div>
                    <div className="cardtitle">Backend module coverage details</div>
                    <div className="subtle">Search, filter, and sort all measured modules</div>
                  </div>
                  <div className="toolbar-controls sq-mod-controls">
                    <div className="search-wrap" style={{ minWidth: '200px', flex: '0 1 230px' }}>
                      <Icon name="search" />
                      <input
                        className="query"
                        placeholder="Search module filename or path..."
                        aria-label="Search backend modules"
                        value={modSearch}
                        onChange={(e) => setModSearch(e.target.value)}
                      />
                    </div>
                    <CustomSelect
                      size="sm"
                      ariaLabel="Filter modules by coverage status"
                      value={modCoverageFilter}
                      onChange={setModCoverageFilter}
                      options={[
                        { value: 'all', label: 'All modules' },
                        { value: 'full', label: 'Fully covered' },
                        { value: 'partial', label: 'Partially covered' },
                        { value: 'uncovered', label: 'Uncovered' },
                      ]}
                    />
                    <CustomSelect
                      size="sm"
                      ariaLabel="Sort backend modules"
                      value={modSort}
                      onChange={setModSort}
                      options={[
                        { value: 'default', label: 'Default priority' },
                        { value: 'name:asc', label: 'Module name (A–Z)' },
                        { value: 'name:desc', label: 'Module name (Z–A)' },
                        { value: 'stmt:desc', label: 'Statement % (high–low)' },
                        { value: 'stmt:asc', label: 'Statement % (low–high)' },
                        { value: 'branch:desc', label: 'Branch % (high–low)' },
                        { value: 'branch:asc', label: 'Branch % (low–high)' },
                      ]}
                    />
                  </div>
                </div>

                {filteredModules.length === 0 ? (
                  <EmptyState
                    icon="search"
                    title="No matching modules"
                    description="Clear or adjust your module search or coverage status filter."
                  />
                ) : (
                  <>
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Module</th>
                            <th>Statements</th>
                            <th>Branches</th>
                            <th>Uncovered Lines / Branches</th>
                          </tr>
                        </thead>
                        <tbody>
                          {pagedModules.map((m) => {
                            const uncoveredStmts =
                              m.uncovered_statements ?? Math.max(0, m.statements - m.covered_statements);
                            const uncoveredBranchesTotal =
                              m.uncovered_branches ?? Math.max(0, m.branches - m.covered_branches);
                            const missingLines = m.missing_lines || [];
                            const missingBranches = m.missing_branches || [];
                            const hasUncovered =
                              uncoveredStmts > 0 || missingLines.length > 0 || missingBranches.length > 0;
                            const isExpanded = expandedModule === m.module;
                            const showAll = Boolean(showAllRefsFor[m.module]);
                            const displayedLines = showAll ? missingLines : missingLines.slice(0, 20);
                            const displayedBranches = showAll
                              ? missingBranches
                              : missingBranches.slice(0, 20);

                            return (
                              <Fragment key={m.module}>
                                <tr>
                                  <td>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                      <b style={{ fontFamily: 'ui-monospace, Menlo, monospace', fontSize: '12px' }}>
                                        {shortModuleName(m.module)}
                                      </b>
                                      {m.is_core_screening && <Badge variant="live">Core screening</Badge>}
                                    </div>
                                  </td>
                                  <td style={{ whiteSpace: 'nowrap' }}>
                                    <b>{Number(m.statement_pct).toFixed(1)}%</b>{' '}
                                    <span className="subtle">
                                      ({m.covered_statements}/{m.statements})
                                    </span>
                                  </td>
                                  <td style={{ whiteSpace: 'nowrap' }}>
                                    {m.branches === 0 || m.branch_pct === null ? (
                                      <span className="subtle" title="No executable conditional branches in this file">
                                        <b>N/A</b> (0 branches)
                                      </span>
                                    ) : (
                                      <>
                                        <b>{Number(m.branch_pct).toFixed(1)}%</b>{' '}
                                        <span className="subtle">
                                          ({m.covered_branches}/{m.branches})
                                        </span>
                                      </>
                                    )}
                                  </td>
                                  <td>
                                    {!hasUncovered ? (
                                      <span className="status short">0 missed</span>
                                    ) : (
                                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                        <span className="subtle" style={{ fontSize: '12px' }}>
                                          <b>{uncoveredStmts}</b> stmt ({missingLines.length} line
                                          {missingLines.length === 1 ? '' : 's'}) ·{' '}
                                          <b>{uncoveredBranchesTotal}</b> branch
                                          {uncoveredBranchesTotal === 1 ? '' : 'es'}
                                        </span>
                                        <Button
                                          variant="tertiary"
                                          size="sm"
                                          onClick={() =>
                                            setExpandedModule(isExpanded ? null : m.module)
                                          }
                                        >
                                          {isExpanded
                                            ? 'Hide refs'
                                            : `Inspect (${uncoveredStmts} / ${uncoveredBranchesTotal})`}
                                        </Button>
                                      </div>
                                    )}
                                  </td>
                                </tr>
                                {isExpanded && hasUncovered && (
                                  <tr>
                                    <td colSpan={4} style={{ whiteSpace: 'normal' }}>
                                      <div className="test-detail-box" style={{ whiteSpace: 'normal' }}>
                                        <div>
                                          <b>Coverage Breakdown:</b> {uncoveredStmts} uncovered statement(s) across{' '}
                                          {missingLines.length} source line(s) · {uncoveredBranchesTotal} missed branch arc(s) (
                                          {missingBranches.length} branch transition ref(s)).
                                        </div>
                                        {missingLines.length > 0 && (
                                          <div>
                                            <b>
                                              Uncovered Lines (
                                              {missingLines.length > 20 && !showAll
                                                ? `showing first 20 of ${missingLines.length}`
                                                : `all ${missingLines.length}`}
                                              ):
                                            </b>{' '}
                                            <span style={{ fontFamily: 'ui-monospace, Menlo, monospace' }}>
                                              {displayedLines.join(', ')}
                                            </span>
                                          </div>
                                        )}
                                        {missingBranches.length > 0 && (
                                          <div>
                                            <b>
                                              Uncovered Branches (
                                              {missingBranches.length > 20 && !showAll
                                                ? `showing first 20 of ${missingBranches.length}`
                                                : `all ${missingBranches.length}`}
                                              ):
                                            </b>{' '}
                                            <span style={{ fontFamily: 'ui-monospace, Menlo, monospace' }}>
                                              {displayedBranches.join(', ')}
                                            </span>
                                          </div>
                                        )}
                                        {(missingLines.length > 20 || missingBranches.length > 20) && (
                                          <div>
                                            <Button
                                              variant="secondary"
                                              size="sm"
                                              onClick={() =>
                                                setShowAllRefsFor((prev) => ({
                                                  ...prev,
                                                  [m.module]: !prev[m.module],
                                                }))
                                              }
                                            >
                                              {showAll
                                                ? 'Show compact preview (20)'
                                                : `Show all ${missingLines.length} lines & ${missingBranches.length} branches`}
                                            </Button>
                                          </div>
                                        )}
                                      </div>
                                    </td>
                                  </tr>
                                )}
                              </Fragment>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>

                    <Pagination
                      page={modPage}
                      pageSize={modPageSize}
                      total={filteredModules.length}
                      itemLabel="module"
                      pageSizeOptions={[5, 10, 20]}
                      onPageChange={setModPage}
                      onPageSizeChange={setModPageSize}
                    />
                  </>
                )}
              </div>
            </div>
          )}
        </>
      )}

      {/* TAB 2: WHITE-BOX ANALYSIS */}
      {tab === 'whitebox' && cfg && (
        <div style={{ display: 'grid', gap: '14px' }}>
          <div className="card">
            <div className="cardhead">
              <div>
                <div className="cardtitle">Control Flow Graph — {cfg.function_name}()</div>
                <div className="subtle">{cfg.source_file}</div>
              </div>
              <Badge variant="neutral">
                {cfg.metrics.feasible_basis_paths_count ?? paths.length} Feasible Basis Paths
              </Badge>
            </div>

            <div className="cfg-formula-box">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', alignItems: 'baseline' }}>
                <div className="cfg-formula-eq">{cfg.metrics.formula}</div>
                <div className="subtle" style={{ fontSize: '12px' }}>
                  Decision-point check: <b>{cfg.metrics.decision_formula}</b> (N={cfg.metrics.nodes_count}, E={cfg.metrics.edges_count}, P={cfg.metrics.connected_components})
                </div>
              </div>
              {cfg.metrics.basis_discrepancy_note && (
                <div className="subtle" style={{ marginTop: '6px', fontSize: '12px', lineHeight: 1.45 }}>
                  <b>Basis-set verification note:</b> {cfg.metrics.basis_discrepancy_note}
                </div>
              )}
            </div>

            <ControlFlowGraph
              cfg={cfg}
              activePath={activePath}
              onClearPath={() => setSelectedPathId(null)}
            />
          </div>

          <div className="card data-card">
            <div className="cardhead">
              <div>
                <div className="cardtitle">
                  Independent feasible execution paths ({paths.length})
                </div>
                <div className="subtle">
                  Each card represents a strictly distinct, linearly independent CFG basis route covering all 39 edges (6 per page)
                </div>
              </div>
              {activePath && (
                <Button variant="secondary" size="sm" onClick={() => setSelectedPathId(null)}>
                  Clear selection ({activePath.path_id})
                </Button>
              )}
            </div>

            <div style={{ padding: '0 18px 16px', display: 'grid', gap: '12px' }}>
              {activePath && (
                <div className="cfg-selected-banner">
                  <span>
                    Highlighting <b>{activePath.path_id}: {activePath.title}</b> ({activePath.nodes.join(' → ')})
                  </span>
                  <Button variant="tertiary" size="sm" onClick={() => setSelectedPathId(null)}>
                    Clear selection
                  </Button>
                </div>
              )}

              <div className="cfg-paths-3col">
                {pagedPaths.map((p) => {
                  const isSelected = p.path_id === selectedPathId;
                  return (
                    <button
                      key={p.path_id}
                      type="button"
                      className={`cfg-path-card${isSelected ? ' is-active' : ''}`}
                      onClick={() => setSelectedPathId(isSelected ? null : p.path_id)}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '6px' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '7px', minWidth: 0 }}>
                          <span className="version-pill">{p.path_id}</span>
                          <b style={{ fontSize: '12.5px', textAlign: 'left' }}>{p.title}</b>
                        </div>
                        <span
                          className={`status ${
                            p.status === 'passed' ? 'short' : p.status === 'failed' ? 'reject' : 'closed'
                          }`}
                        >
                          {p.status === 'passed' ? 'Passed' : p.status === 'failed' ? 'Failed' : 'Not Tested'}
                        </span>
                      </div>

                      <div style={{ fontSize: '11.5px', color: 'var(--muted)' }}>
                        <b>Condition:</b> {p.conditions}
                      </div>
                      <div
                        style={{
                          fontSize: '11px',
                          fontFamily: 'ui-monospace, Menlo, monospace',
                          color: 'var(--ink)',
                          wordBreak: 'break-word',
                        }}
                      >
                        {p.nodes.join(' → ')}
                      </div>
                      <div style={{ fontSize: '11.5px', color: 'var(--subtle)' }}>
                        <b>Expected:</b> {p.expected_outcome}
                      </div>
                      <div style={{ fontSize: '11px', color: p.status === 'passed' ? 'var(--green)' : 'var(--subtle)' }}>
                        {p.actual_result}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <Pagination
              page={pathPage}
              pageSize={6}
              total={paths.length}
              itemLabel="execution path"
              onPageChange={setPathPage}
            />
          </div>
        </div>
      )}

      {/* TAB 3: TEST CASES */}
      {tab === 'cases' && (
        <>
          <div className="card toolbar-card" style={{ marginBottom: '14px' }}>
            <div className="toolbar">
              <div className="search-wrap" style={{ minWidth: '300px' }}>
                <Icon name="search" />
                <input
                  className="query"
                  placeholder="Search test ID, scenario, module or expected outcome..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
              <div className="toolbar-controls">
                <CustomSelect
                  ariaLabel="Filter tests by module"
                  value={moduleFilter}
                  onChange={(val) => setModuleFilter(val)}
                  options={moduleOptions}
                />
                <CustomSelect
                  ariaLabel="Filter tests by status"
                  value={statusFilter}
                  onChange={(val) => setStatusFilter(val)}
                  options={[
                    { value: 'all', label: 'All statuses' },
                    { value: 'passed', label: 'Passed' },
                    { value: 'failed', label: 'Failed' },
                    { value: 'skipped', label: 'Skipped' },
                  ]}
                />
              </div>
            </div>
          </div>

          <div className="card data-card">
            {!hasExecutedReport ? (
              <EmptyState
                icon="check"
                title="No test run recorded yet"
                description="Execute the automated Pytest suite to populate live case results, timings, and failure tracebacks."
                action={
                  <Button variant="primary" loading={running} onClick={handleRunTests}>
                    Run Tests
                  </Button>
                }
              />
            ) : filteredTests.length === 0 ? (
              <EmptyState
                icon="search"
                title="No matching test cases"
                description="Clear or adjust your search query or module/status filters."
              />
            ) : (
              <>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Test ID</th>
                        <th>Module</th>
                        <th>Test Scenario</th>
                        <th>Expected Result</th>
                        <th>Status</th>
                        <th>Duration</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pagedTests.map((tc) => {
                        const isExpanded = expandedTestId === tc.test_id;
                        return (
                          <Fragment key={tc.test_id}>
                            <tr
                              style={{ cursor: 'pointer' }}
                              tabIndex={0}
                              onClick={() => setExpandedTestId(isExpanded ? null : tc.test_id)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter' || e.key === ' ') {
                                  e.preventDefault();
                                  setExpandedTestId(isExpanded ? null : tc.test_id);
                                }
                              }}
                            >
                              <td>
                                <b>{tc.test_id}</b>
                              </td>
                              <td>
                                <span className="version-pill">{tc.module}</span>
                              </td>
                              <td className="narrative-cell">
                                <b>{tc.scenario}</b>
                              </td>
                              <td className="narrative-cell">{tc.expected_result}</td>
                              <td>
                                <span
                                  className={`status ${
                                    tc.status === 'passed'
                                      ? 'short'
                                      : tc.status === 'skipped'
                                      ? 'wait'
                                      : 'reject'
                                  }`}
                                >
                                  {tc.status}
                                </span>
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>{tc.duration_ms} ms</td>
                            </tr>
                            {isExpanded && (
                              <tr>
                                <td colSpan={6}>
                                  <div className="test-detail-box">
                                    <div>
                                      <b>Technical Test Function:</b>{' '}
                                      <span style={{ fontFamily: 'ui-monospace, Menlo, monospace' }}>
                                        {tc.name}
                                      </span>
                                    </div>
                                    <div>
                                      <b>Actual Execution Result:</b> {tc.actual_result}
                                    </div>
                                  </div>
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <Pagination
                  page={testPage}
                  pageSize={testPageSize}
                  total={filteredTests.length}
                  itemLabel="test case"
                  pageSizeOptions={[5, 10, 20]}
                  onPageChange={setTestPage}
                  onPageSizeChange={setTestPageSize}
                />
              </>
            )}
          </div>
        </>
      )}

      {/* TAB 4: PARSING RELIABILITY */}
      {tab === 'parsing' && (
        <div style={{ display: 'grid', gap: '14px' }}>
          <div className="parsing-kpis-compact">
            <div className="kpi">
              <div className="klabel">Resumes Processed</div>
              <div className="kval">{parsing.total_resumes_processed ?? 0}</div>
              <div className="ksub">Stored application records</div>
            </div>
            <div className="kpi">
              <div className="klabel">Automated Pass Rate (&gt;= 0.60)</div>
              <div className="kval">
                {parsing.confidence_pass_rate_pct !== undefined
                  ? `${Number(parsing.confidence_pass_rate_pct).toFixed(1)}%`
                  : '0.0%'}
              </div>
              <div className="ksub">{parsing.confidence_pass_count ?? 0} original parses &gt;= 0.60</div>
            </div>
            <div className="kpi">
              <div className="klabel">Low-Confidence Resumes</div>
              <div className="kval">{parsing.low_confidence_count ?? 0}</div>
              <div className="ksub">Original confidence &lt; 0.60</div>
            </div>
            <div className="kpi">
              <div className="klabel">Recorded Parsing Failures</div>
              <div className="kval">{parsing.recorded_parsing_failures ?? 0}</div>
              <div className="ksub">Original empty or unreadable text</div>
            </div>
            <div className="kpi">
              <div className="klabel">Pending Manual Review</div>
              <div className="kval">{parsing.manual_review_count ?? 0}</div>
              <div className="ksub">Awaiting human verification</div>
            </div>
            <div className="kpi">
              <div className="klabel">Manually Verified</div>
              <div className="kval">{parsing.manually_verified_count ?? 0}</div>
              <div className="ksub">Human-assisted recovery</div>
            </div>
          </div>

          <div className="card">
            <div className="cardhead">
              <div>
                <div className="cardtitle">Baseline comparison disclosure</div>
                <div className="subtle">
                  Historical benchmark vs. measured automated confidence-threshold pass rate (not directly equivalent metrics)
                </div>
              </div>
            </div>
            <div className="panelgrid">
              <div className="policy-note">
                <b>
                  Historical Case Study Baseline: {Number(parsing.historical_baseline_pct ?? 71).toFixed(1)}% success /{' '}
                  {Number(parsing.historical_failure_baseline_pct ?? 29).toFixed(1)}% failure
                </b>
                <div style={{ marginTop: '4px' }}>
                  Represents legacy parsing success (71%) and failure (29%) rates cited in the original case study prior to rule-based confidence gating.
                </div>
              </div>
              <div className="policy-note">
                <b>
                  Measured Automated Confidence Pass Rate:{' '}
                  {Number(parsing.confidence_pass_rate_pct ?? 0).toFixed(1)}%
                </b>
                <div style={{ marginTop: '4px' }}>{parsing.measurement_note}</div>
              </div>
            </div>
          </div>

          <div className="card data-card">
            <div className="cardhead">
              <div>
                <div className="cardtitle">Silent parsing failure prevention checks</div>
                <div className="subtle">
                  Automated guardrails confirming unreadable or low-confidence resumes route to Manual Review instead of silent rejection
                </div>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Verification Guard</th>
                    <th>Test Case</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {SILENT_FAILURE_TESTS.map((item) => {
                    const tc = testsByName[item.name];
                    const statusVal = tc ? tc.status : 'not_tested';
                    return (
                      <tr key={item.name}>
                        <td>
                          <b>{item.label}</b>
                        </td>
                        <td style={{ fontFamily: 'ui-monospace, Menlo, monospace', fontSize: '12px' }}>
                          {item.name}
                        </td>
                        <td>
                          <span
                            className={`status ${
                              statusVal === 'passed' ? 'short' : statusVal === 'failed' ? 'reject' : 'closed'
                            }`}
                          >
                            {statusVal === 'passed' ? 'Passed' : statusVal === 'failed' ? 'Failed' : 'Not Yet Tested'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
