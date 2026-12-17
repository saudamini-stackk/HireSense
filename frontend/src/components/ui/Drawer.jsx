import { useEffect } from 'react';
import { createPortal } from 'react-dom';
import Icon from '../Icon';

export default function Drawer({ open, onClose, title, subtitle, badge, footer, children }) {
  useEffect(() => {
    if (!open) return undefined;
    const handleKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', handleKey);
    return () => document.removeEventListener('keydown', handleKey);
  }, [open, onClose]);

  if (!open) return null;

  return createPortal(
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="drawer-panel">
        <div className="drawer-header">
          <div>
            {badge}
            <h2>{title}</h2>
            {subtitle && (
              <div className="subtle" style={{ marginTop: '4px' }}>
                {subtitle}
              </div>
            )}
          </div>
          <button
            type="button"
            className="ghost-btn"
            onClick={onClose}
            aria-label="Close panel"
          >
            <Icon name="close" />
          </button>
        </div>
        <div className="drawer-body">{children}</div>
        {footer && <div className="drawer-footer">{footer}</div>}
      </div>
    </div>,
    document.body
  );
}
