import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LogOut, Settings, User as UserIcon } from 'lucide-react';

/**
 * Shared portal-mounted recruiter profile popover triggered from Topbar avatar or Sidebar card.
 */
export default function ProfilePopover({
  triggerRef,
  open,
  onClose,
  user,
  onMyProfile,
  onSettings,
  onSignOut,
  placement = 'bottom-end',
}) {
  const menuRef = useRef(null);
  const [posStyle, setPosStyle] = useState(null);

  useEffect(() => {
    if (!open) return;

    const updatePos = () => {
      if (!triggerRef.current) return;
      const rect = triggerRef.current.getBoundingClientRect();
      const popWidth = 256;

      if (placement === 'top-start') {
        const left = Math.min(Math.max(12, rect.left), window.innerWidth - popWidth - 12);
        setPosStyle({
          position: 'fixed',
          left: `${left}px`,
          bottom: `${window.innerHeight - rect.top + 8}px`,
          width: `${popWidth}px`,
          zIndex: 9999,
        });
      } else {
        const left = Math.min(
          Math.max(12, rect.right - popWidth),
          window.innerWidth - popWidth - 12
        );
        setPosStyle({
          position: 'fixed',
          left: `${left}px`,
          top: `${rect.bottom + 8}px`,
          width: `${popWidth}px`,
          zIndex: 9999,
        });
      }
    };

    updatePos();

    const handleOutside = (e) => {
      if (triggerRef.current?.contains(e.target) || menuRef.current?.contains(e.target)) return;
      onClose?.();
    };
    const handleEsc = (e) => {
      if (e.key === 'Escape') {
        onClose?.();
        triggerRef.current?.focus();
      }
    };

    window.addEventListener('resize', updatePos);
    window.addEventListener('scroll', updatePos, true);
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEsc);
    return () => {
      window.removeEventListener('resize', updatePos);
      window.removeEventListener('scroll', updatePos, true);
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEsc);
    };
  }, [open, placement, onClose, triggerRef]);

  if (!open || !posStyle) return null;

  return createPortal(
    <div
      ref={menuRef}
      className="hs-profile-popover"
      style={posStyle}
      role="menu"
      aria-label="Recruiter account menu"
    >
      <div className="hs-profile-header">
        <div className="avatar">{user?.initials || 'HR'}</div>
        <div className="hs-profile-identity">
          <b>{user?.full_name || 'Recruiter'}</b>
          <span>{user?.email || 'recruiter@example.com'}</span>
          <small>{user?.role || 'Lead Recruiter'}</small>
        </div>
      </div>

      <div className="hs-profile-divider" />

      <div className="hs-profile-actions">
        <button
          type="button"
          role="menuitem"
          className="hs-profile-item"
          onClick={() => {
            onClose?.();
            onMyProfile?.();
          }}
        >
          <UserIcon size={14} aria-hidden="true" />
          <span>My Profile</span>
        </button>
        <button
          type="button"
          role="menuitem"
          className="hs-profile-item"
          onClick={() => {
            onClose?.();
            onSettings?.();
          }}
        >
          <Settings size={14} aria-hidden="true" />
          <span>Settings</span>
        </button>
      </div>

      <div className="hs-profile-divider" />

      <div className="hs-profile-actions">
        <button
          type="button"
          role="menuitem"
          className="hs-profile-item is-danger"
          onClick={() => {
            onClose?.();
            onSignOut?.();
          }}
        >
          <LogOut size={14} aria-hidden="true" />
          <span>Sign Out</span>
        </button>
      </div>
    </div>,
    document.body
  );
}
