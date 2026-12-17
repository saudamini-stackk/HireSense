const TIE_RULE_TOOLTIP =
  'Ranked within each job among scored Shortlisted and Waitlisted applications. Equal screening scores are tie-broken deterministically by extracted experience years, then application timestamp.';

export default function CandidateTable({
  candidates,
  onSelectCandidate,
  showRank = false,
  showCriteriaVersion = false,
}) {
  const handleKeyDown = (event, candidate) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onSelectCandidate(candidate);
    }
  };

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {showRank && <th title={TIE_RULE_TOOLTIP}>Job Rank</th>}
            <th>Candidate</th>
            <th>Applied position</th>
            <th>Score</th>
            {showCriteriaVersion && <th>Criteria</th>}
            <th>Status</th>
            <th>Applied date</th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((candidate) => {
            const displayId = candidate.candidate_code || candidate.id;
            const hasNumericRank = candidate.rank !== null && candidate.rank !== undefined;
            return (
              <tr
                key={candidate.id}
                tabIndex={0}
                style={{ cursor: 'pointer' }}
                onClick={() => onSelectCandidate(candidate)}
                onKeyDown={(e) => handleKeyDown(e, candidate)}
              >
                {showRank && (
                  <td>
                    {hasNumericRank ? (
                      <span
                        className="rank-pill"
                        title={candidate.tie_note || TIE_RULE_TOOLTIP}
                      >
                        #{candidate.rank}
                        {candidate.is_tied ? ' · Score tie' : ''}
                      </span>
                    ) : (
                      <span
                        className="subtle"
                        style={{ fontSize: '12px' }}
                        title="Only scored Shortlisted and Waitlisted applications receive a job rank."
                      >
                        Not Ranked
                      </span>
                    )}
                  </td>
                )}
                <td>
                  <div className="person">
                    <span className="avatar">{candidate.initials}</span>
                    <div>
                      {candidate.name}
                      <div className="subtle" style={{ fontSize: '10.5px', marginTop: '2px' }}>
                        {displayId}
                      </div>
                    </div>
                  </div>
                </td>
                <td>{candidate.job}</td>
                <td>
                  {candidate.score === null || candidate.score === undefined
                    ? '—'
                    : `${candidate.score}/100`}
                </td>
                {showCriteriaVersion && (
                  <td>
                    {candidate.criteria_version ? (
                      <span className="version-pill">v{candidate.criteria_version}</span>
                    ) : (
                      '—'
                    )}
                  </td>
                )}
                <td>
                  <span className={`status ${candidate.type}`}>{candidate.status}</span>
                </td>
                <td>{candidate.date}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
