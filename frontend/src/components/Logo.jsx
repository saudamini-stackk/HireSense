export default function Logo({ useWordmark = true }) {
  return (
    <div className="logo">
      <span className="mark" />
      {useWordmark ? <span className="wordmark">HireSense</span> : <span>HireSense</span>}
    </div>
  );
}
