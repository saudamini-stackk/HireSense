import Icon from '../Icon';

export default function EmptyState({ icon = 'briefcase', title, description, action }) {
  return (
    <div className="empty-state">
      <div className="empty-icon">
        <Icon name={icon} />
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
      {action && <div style={{ marginTop: '6px' }}>{action}</div>}
    </div>
  );
}
