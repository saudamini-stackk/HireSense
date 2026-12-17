export default function PageTransition({ routeKey, children }) {
  return (
    <div key={routeKey} className="page-enter">
      {children}
    </div>
  );
}
