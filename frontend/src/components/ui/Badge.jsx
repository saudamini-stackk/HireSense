export default function Badge({ variant = 'baseline', dark = false, children }) {
  const cls = ['source-badge', variant, dark ? 'dark' : ''].filter(Boolean).join(' ');
  return <span className={cls}>{children}</span>;
}
