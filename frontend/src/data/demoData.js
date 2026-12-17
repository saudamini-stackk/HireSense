// Shared navigation and filter constants for HireSense.

export const DEMO_CREDENTIALS = {
  email: 'recruiter@example.com',
  password: 'hiresense-demo',
};

export const NAV_GROUPS = [
  {
    group: 'Recruitment',
    items: [
      { label: 'Overview', path: '/overview', icon: 'grid' },
      { label: 'Job openings', path: '/jobs', icon: 'briefcase' },
      { label: 'Candidates', path: '/candidates', icon: 'users' },
      { label: 'Resume Intake', path: '/resume-intake', icon: 'file' },
      { label: 'Comparison', path: '/comparison', icon: 'compare' },
      { label: 'Manual review', path: '/manual-review', icon: 'clipboard' },
    ],
  },
  {
    group: 'Governance',
    items: [
      { label: 'Fairness audit', path: '/fairness-audit', icon: 'scale' },
      { label: 'Audit trail', path: '/audit-trail', icon: 'clock' },
      { label: 'System quality', path: '/system-quality', icon: 'chart' },
      { label: 'Settings', path: '/settings', icon: 'settings' },
    ],
  },
];

export const APPLICATION_STATUS_FILTERS = [
  'All Applications',
  'Shortlisted',
  'Waitlisted',
  'Rejected',
  'Manual review',
];

// Keep alias export for backwards compatibility across imports
export const CANDIDATE_FILTERS = APPLICATION_STATUS_FILTERS;
