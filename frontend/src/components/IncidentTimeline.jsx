function statusOf(incident) {
  if (!incident.resolved_at) return 'recovering'
  return incident.success ? 'recovered' : 'failed'
}

function AttemptChain({ attempts }) {
  if (!attempts || attempts.length === 0) return <span className="chain">—</span>
  return (
    <span className="chain">
      {attempts.map((a, i) => (
        <span key={i}>
          {i > 0 && ' → '}
          {a.action} <span className={a.outcome === 'success' ? 'ok' : 'bad'}>
            {a.outcome === 'success' ? '✓' : '✗'}
          </span>
        </span>
      ))}
    </span>
  )
}

export default function IncidentTimeline({ incidents }) {
  if (!incidents || incidents.length === 0) {
    return (
      <div className="incidents">
        <div className="incidents-empty">No incidents yet — trigger a fault above to see detection → recovery in action.</div>
      </div>
    )
  }
  return (
    <div className="incidents">
      {incidents.map((inc) => {
        const status = statusOf(inc)
        return (
          <div key={inc.id} className="incident-row">
            <span className="ts">{new Date(inc.created_at).toLocaleTimeString()}</span>
            <span className="target">{inc.target}</span>
            <span className="diag">
              {inc.fault_injected} → <strong>{inc.diagnosis || '…'}</strong>
              {inc.diagnosis_confidence != null && ` (${(inc.diagnosis_confidence * 100).toFixed(0)}%)`}
            </span>
            <AttemptChain attempts={inc.attempts} />
            <span className={`status-pill ${status}`}>{status}</span>
            <span className="mono">{inc.mttr_s != null ? `${inc.mttr_s.toFixed(1)}s` : '-'}</span>
          </div>
        )
      })}
    </div>
  )
}
