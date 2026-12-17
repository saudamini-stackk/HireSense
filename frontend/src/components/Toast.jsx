import Icon from './Icon';

export default function Toast({ message, variant = 'default', visible }) {
  return (
    <div
      className={`toast${visible ? ' show' : ''}${variant === 'error' ? ' error' : ''}`}
      role="status"
      aria-live="polite"
    >
      <Icon name={variant === 'error' ? 'alert' : 'check'} />
      <span>{message}</span>
    </div>
  );
}
