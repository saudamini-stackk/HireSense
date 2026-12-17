import { useEffect, useState } from 'react';
import { DEMO_CREDENTIALS } from '../data/demoData';
import { useAuth } from '../context/AuthContext';
import Icon from '../components/Icon';
import Logo from '../components/Logo';

export default function LoginPage({ onSuccess, onReplayIntro }) {
  const { login, sessionNotice, clearSessionNotice } = useAuth();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(false);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState('');
  const [noticeType, setNoticeType] = useState('error');
  // Hosted deployments return demo_autofill_enabled: false from /api/health.
  const [demoAutofillEnabled, setDemoAutofillEnabled] = useState(Boolean(import.meta.env.DEV));

  useEffect(() => {
    let active = true;
    fetch('/api/health')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && typeof data?.demo_autofill_enabled === 'boolean') {
          setDemoAutofillEnabled(data.demo_autofill_enabled);
        }
      })
      .catch(() => {
        // Leave default state when health endpoint is unreachable before login.
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (sessionNotice) {
      setNotice(sessionNotice);
      setNoticeType('error');
    }
  }, [sessionNotice]);

  const handleDemoFill = () => {
    if (!demoAutofillEnabled) return;
    clearSessionNotice();
    setEmail(DEMO_CREDENTIALS.email);
    setPassword(DEMO_CREDENTIALS.password);
    setNoticeType('info');
    setNotice('Demo recruiter credentials filled. Select Sign In to continue.');
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    clearSessionNotice();
    setNotice('');
    setLoading(true);
    try {
      await login(email, password, remember);
      onSuccess?.();
    } catch (err) {
      setNoticeType('error');
      setNotice(err.message || 'Sign in failed. Please verify your credentials.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="login">
      <header className="login-header">
        <Logo />
        <span className="label-divider" />
        <span className="system-label">APPLICANT TRACKING SYSTEM</span>
        <button type="button" className="secondary replay" onClick={onReplayIntro}>
          <Icon name="replay" /> Replay intro
        </button>
      </header>

      <main className="login-grid">
        <div className="pitch">
          <h1>
            Smarter Hiring.
            <br />
            <em>Fairer Decisions.</em>
          </h1>
          <p>An intelligent recruitment platform for accountable and efficient hiring.</p>
          <div className="features">
            <div className="feature">
              <span>
                <Icon name="layers" />
              </span>
              Intelligent
              <br />
              Screening
            </div>
            <div className="feature">
              <span>
                <Icon name="scale" />
              </span>
              Bias &amp;
              <br />
              Fairness Audits
            </div>
            <div className="feature">
              <span>
                <Icon name="chart" />
              </span>
              Audit &amp;
              <br />
              Traceability
            </div>
          </div>
        </div>

        <div className="art">
          <div className="art-clip">
            <img
              src="/assets/login-reference.png"
              alt="Floating applicant documents and screening confirmation cards"
            />
          </div>
        </div>

        <form className="login-card" onSubmit={handleSubmit}>
          <h2>Welcome Back.</h2>
          <p className="sub">Sign in to your HireSense workspace.</p>

          <label className="field-label" htmlFor="email">
            Work Email
          </label>
          <div className="field">
            <Icon name="mail" />
            <input
              id="email"
              type="email"
              placeholder="name@company.com"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          <label className="field-label" htmlFor="password">
            Password
          </label>
          <div className="field">
            <Icon name="lock" />
            <input
              id="password"
              type={showPassword ? 'text' : 'password'}
              placeholder="Enter your password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
              required
            />
            <button
              type="button"
              className="plain"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              onClick={() => setShowPassword((prev) => !prev)}
            >
              <Icon name={showPassword ? 'eyeOff' : 'eye'} />
            </button>
          </div>

          <div className="form-actions">
            <label>
              <input
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
                disabled={loading}
              />
              Remember me
            </label>
            {demoAutofillEnabled && (
              <button type="button" className="plain" onClick={handleDemoFill} disabled={loading}>
                Demo account <Icon name="chevron" />
              </button>
            )}
          </div>

          <button type="submit" className="primary" disabled={loading}>
            {loading ? 'Signing in...' : 'Sign In'} <Icon name="arrow" />
          </button>

          <div className={`notice${noticeType === 'info' ? ' info' : ''}`} role="status">
            {notice}
          </div>

          <div className="secure">
            <Icon name="shield" />
            Authorized personnel only.
          </div>
        </form>
      </main>

      <footer className="login-footer">HireSense</footer>
    </section>
  );
}
