export default function Header({ policy, onSetPolicy, clusterTime }) {
  const options = [
    { key: 'off', label: 'Off' },
    { key: 'static', label: 'Static Rules' },
    { key: 'bandit', label: 'Adaptive Bandit' }
  ]
  return (
    <div className="header">
      <div>
        <h1>Adaptive Self-Healing Kubernetes Platform</h1>
        <div className="sub">detect → diagnose → decide → recover → verify → learn</div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <div className="clock">{clusterTime ? new Date(clusterTime).toLocaleTimeString() : '--:--:--'}</div>
        <div className="policy-toggle">
          {options.map((o) => (
            <button
              key={o.key}
              className={policy === o.key ? 'active' : ''}
              onClick={() => onSetPolicy(o.key)}
            >
              {o.label}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
