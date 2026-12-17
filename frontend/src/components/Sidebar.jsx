import { useRef, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { NAV_GROUPS } from '../data/demoData';
import Icon from './Icon';
import Logo from './Logo';
import ProfilePopover from './ui/ProfilePopover';

export default function Sidebar({ user, onSignOut }) {
  const navigate = useNavigate();
  const [profileOpen, setProfileOpen] = useState(false);
  const accountBtnRef = useRef(null);

  return (
    <aside className="sidebar" aria-label="Workspace navigation">
      <Logo />
      <nav className="nav">
        {NAV_GROUPS.map((section) => (
          <div key={section.group}>
            <div className="nav-group">{section.group}</div>
            {section.items.map((item) => (
              <NavLink
                key={item.path}
                to={item.path}
                className={({ isActive }) => `navitem${isActive ? ' active' : ''}`}
              >
                <Icon name={item.icon} />
                <span>{item.label}</span>
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <button type="button" className="navitem" onClick={onSignOut}>
          <Icon name="logout" />
          <span>Sign out</span>
        </button>
        <button
          ref={accountBtnRef}
          type="button"
          className={`account account-btn${profileOpen ? ' is-open' : ''}`}
          aria-label="Open recruiter profile menu"
          aria-haspopup="menu"
          aria-expanded={profileOpen}
          onClick={() => setProfileOpen((prev) => !prev)}
        >
          <div className="avatar">{user?.initials || 'HR'}</div>
          <div className="account-meta">
            <b>{user?.full_name || 'Recruiter'}</b>
            <small>{user?.email || 'recruiter@example.com'}</small>
          </div>
        </button>

        <ProfilePopover
          triggerRef={accountBtnRef}
          open={profileOpen}
          onClose={() => setProfileOpen(false)}
          user={user}
          placement="top-start"
          onMyProfile={() => navigate('/settings?section=profile')}
          onSettings={() => navigate('/settings')}
          onSignOut={onSignOut}
        />
      </div>
    </aside>
  );
}
