import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Icon from './Icon';
import Badge from './ui/Badge';
import ProfilePopover from './ui/ProfilePopover';

export default function Topbar({ currentPageLabel, user, onGlobalSearch, onSignOut }) {
  const navigate = useNavigate();
  const [profileOpen, setProfileOpen] = useState(false);
  const avatarBtnRef = useRef(null);

  return (
    <header className="topbar">
      <div className="breadcrumbs">
        <span>HireSense</span>
        <span className="crumb-sep">/</span>
        <b>{currentPageLabel}</b>
      </div>
      <div className="tools">
        <button type="button" className="searchGlobal" onClick={onGlobalSearch}>
          <Icon name="search" /> Search candidates
        </button>
        <Badge variant="live">API connected</Badge>
        <button
          ref={avatarBtnRef}
          type="button"
          className="avatar avatar-btn"
          aria-label="Open recruiter profile menu"
          aria-haspopup="menu"
          aria-expanded={profileOpen}
          title={user?.email || 'Recruiter account'}
          onClick={() => setProfileOpen((prev) => !prev)}
        >
          {user?.initials || 'HR'}
        </button>

        <ProfilePopover
          triggerRef={avatarBtnRef}
          open={profileOpen}
          onClose={() => setProfileOpen(false)}
          user={user}
          placement="bottom-end"
          onMyProfile={() => navigate('/settings?section=profile')}
          onSettings={() => navigate('/settings')}
          onSignOut={onSignOut}
        />
      </div>
    </header>
  );
}
