import { Outlet, useLocation } from 'react-router-dom';
import { NAV_GROUPS } from '../data/demoData';
import Sidebar from './Sidebar';
import Topbar from './Topbar';
import PageTransition from './ui/PageTransition';

const PATH_TO_LABEL = NAV_GROUPS.flatMap((g) => g.items).reduce((acc, item) => {
  acc[item.path] = item.label;
  return acc;
}, {});

export default function WorkspaceLayout({ user, onSignOut, onGlobalSearch }) {
  const location = useLocation();
  const currentPageLabel = location.pathname.startsWith('/candidates/')
    ? 'Candidate profile'
    : PATH_TO_LABEL[location.pathname] || 'Overview';

  return (
    <section className="workspace">
      <Sidebar user={user} onSignOut={onSignOut} />
      <main className="main">
        <Topbar
          currentPageLabel={currentPageLabel}
          user={user}
          onGlobalSearch={onGlobalSearch}
          onSignOut={onSignOut}
        />
        <div className="content">
          <PageTransition routeKey={location.pathname}>
            <Outlet />
          </PageTransition>
        </div>
      </main>
    </section>
  );
}
