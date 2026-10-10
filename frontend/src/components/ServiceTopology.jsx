const ORDER = ['gateway', 'orders', 'payments', 'dbsvc']

function ServiceCard({ svc }) {
  const state = svc.state || 'healthy'
  return (
    <div className="card service-card">
      <div className="svc-head">
        <span className="svc-name">{svc.name}</span>
        <span className={`badge ${state}`}>{state}</span>
      </div>
      <div className="metrics-grid">
        <span className="label">replicas</span>
        <span>{svc.ready_replicas}/{svc.replicas}</span>
        <span className="label">cpu</span>
        <span>{svc.cpu_pct?.toFixed(1) ?? '-'}%</span>
        <span className="label">mem</span>
        <span>{svc.mem_mb?.toFixed(0) ?? '-'} MB</span>
        <span className="label">error rate</span>
        <span>{((svc.error_rate ?? 0) * 100).toFixed(1)}%</span>
        <span className="label">p95 latency</span>
        <span>{svc.p95_latency_ms?.toFixed(0) ?? '-'} ms</span>
      </div>
    </div>
  )
}

export default function ServiceTopology({ services }) {
  const byName = Object.fromEntries((services || []).map((s) => [s.name, s]))
  return (
    <>
      <div className="topology">
        {ORDER.map((name) =>
          byName[name] ? (
            <ServiceCard key={name} svc={byName[name]} />
          ) : (
            <div key={name} className="card service-card">
              <div className="svc-head">
                <span className="svc-name">{name}</span>
                <span className="badge degraded">unknown</span>
              </div>
            </div>
          )
        )}
        <div className="chain-hint">gateway → orders → {'{payments, dbsvc}'} · payments → dbsvc</div>
      </div>
    </>
  )
}
