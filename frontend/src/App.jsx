import { useCallback, useRef, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import IntroAnimation from './components/IntroAnimation';
import Toast from './components/Toast';
import WorkspaceLayout from './components/WorkspaceLayout';
import ApplicationsPage from './pages/ApplicationsPage';
import AuditTrailPage from './pages/AuditTrailPage';
import CandidateProfilePage from './pages/CandidateProfilePage';
import CandidatesPage from './pages/CandidatesPage';
import ComparisonPage from './pages/ComparisonPage';
import FairnessAuditPage from './pages/FairnessAuditPage';
import JobsPage from './pages/JobsPage';
import LoginPage from './pages/LoginPage';
import ManualReviewPage from './pages/ManualReviewPage';
import OverviewPage from './pages/OverviewPage';
import SettingsPage from './pages/SettingsPage';
import SystemQualityPage from './pages/SystemQualityPage';

function AppRoutes() {
  const navigate = useNavigate();
  const { user, isAuthenticated, checkingSession, logout } = useAuth();

  const [replayCount, setReplayCount] = useState(0);
  const [candidateFilter, setCandidateFilter] = useState('All Applications');
  const [candidateSearch, setCandidateSearch] = useState('');
  const [focusSearchTrigger, setFocusSearchTrigger] = useState(0);

  const [toastState, setToastState] = useState({
    message: '',
    variant: 'default',
    visible: false,
  });
  const toastTimerRef = useRef(null);

  const showToast = useCallback((message, variant = 'default') => {
    setToastState({ message, variant, visible: true });
    clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => {
      setToastState((prev) => ({ ...prev, visible: false }));
    }, 3200);
  }, []);

  const handleLoginSuccess = () => {
    navigate('/overview');
    window.scrollTo(0, 0);
  };

  const handleSignOut = async () => {
    await logout();
    navigate('/login');
    window.scrollTo(0, 0);
  };

  const handleGlobalSearch = () => {
    setCandidateFilter('All Applications');
    setCandidateSearch('');
    setFocusSearchTrigger((c) => c + 1);
    navigate('/candidates');
  };

  const handleNavigateFilteredStatus = useCallback(
    (statusLabel) => {
      setCandidateFilter(statusLabel || 'All Applications');
      setCandidateSearch('');
      navigate('/candidates');
    },
    [navigate]
  );

  if (checkingSession) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'grid',
          placeItems: 'center',
          background: 'var(--ivory)',
          color: 'var(--muted)',
          fontSize: '13.5px',
        }}
      >
        Verifying HireSense session...
      </div>
    );
  }

  return (
    <>
      <Routes>
        <Route
          path="/login"
          element={
            isAuthenticated ? (
              <Navigate to="/overview" replace />
            ) : (
              <>
                <IntroAnimation replayCount={replayCount} />
                <LoginPage
                  onSuccess={handleLoginSuccess}
                  onReplayIntro={() => setReplayCount((c) => c + 1)}
                />
              </>
            )
          }
        />

        <Route
          element={
            isAuthenticated ? (
              <WorkspaceLayout
                user={user}
                onSignOut={handleSignOut}
                onGlobalSearch={handleGlobalSearch}
              />
            ) : (
              <Navigate to="/login" replace />
            )
          }
        >
          <Route
            path="/overview"
            element={<OverviewPage onNavigateStatus={handleNavigateFilteredStatus} />}
          />
          <Route
            path="/jobs"
            element={
              <JobsPage
                onSelectCandidate={(c) => navigate(`/candidates/${c.id}`)}
                onToast={showToast}
              />
            }
          />
          <Route
            path="/candidates"
            element={
              <CandidatesPage
                filter={candidateFilter}
                onFilterChange={setCandidateFilter}
                search={candidateSearch}
                onSearchChange={setCandidateSearch}
                focusSearchTrigger={focusSearchTrigger}
                onToast={showToast}
              />
            }
          />
          <Route
            path="/candidates/:id"
            element={<CandidateProfilePage onToast={showToast} />}
          />
          <Route
            path="/resume-intake"
            element={<ApplicationsPage onToast={showToast} />}
          />
          <Route path="/applications" element={<Navigate to="/resume-intake" replace />} />
          <Route path="/comparison" element={<ComparisonPage />} />
          <Route
            path="/manual-review"
            element={<ManualReviewPage onToast={showToast} />}
          />
          <Route path="/fairness-audit" element={<FairnessAuditPage onToast={showToast} />} />
          <Route path="/audit-trail" element={<AuditTrailPage onToast={showToast} />} />
          <Route path="/system-quality" element={<SystemQualityPage onToast={showToast} />} />
          <Route path="/settings" element={<SettingsPage onToast={showToast} />} />
        </Route>

        <Route
          path="*"
          element={<Navigate to={isAuthenticated ? '/overview' : '/login'} replace />}
        />
      </Routes>

      <Toast
        message={toastState.message}
        variant={toastState.variant}
        visible={toastState.visible}
      />
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
