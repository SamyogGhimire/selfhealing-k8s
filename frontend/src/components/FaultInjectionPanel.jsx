import { useState } from 'react'
import { api } from '../api'

const SERVICES = ['gateway', 'orders', 'payments', 'dbsvc']

const FAULTS = [
  { key: 'cpu_spike', label: 'CPU Spike' },
  { key: 'mem_leak', label: 'Memory Leak' },
  { key: 'bad_config', label: 'Bad Config' },
  { key: 'pod_crash', label: 'Pod Crash' }
]

export default function FaultInjectionPanel({ onFired }) {
  const [busy, setBusy] = useState({})

  const key = (target, fault) => `${target}:${fault}`

  const fire = async (target, fault) => {
    const k = key(target, fault)
    setBusy((b) => ({ ...b, [k]: true }))
    try {
      await api.simulate(fault, target)
      if (onFired) onFired()
    } catch (e) {
      console.error(e)
    } finally {
      setTimeout(() => setBusy((b) => ({ ...b, [k]: false })), 3000)
    }
  }

  const clear = async (target) => {
    try {
      await api.clearFaults(target)
      if (onFired) onFired()
    } catch (e) {
      console.error(e)
    }
  }

  return (
    <div className="fault-grid">
      {SERVICES.map((target) => (
        <div key={target} className="card fault-card">
          <div className="svc-name">{target}</div>
          <div className="fault-buttons">
            {FAULTS.map((f) => (
              <button
                key={f.key}
                disabled={!!busy[key(target, f.key)]}
                onClick={() => fire(target, f.key)}
              >
                {f.label}
              </button>
            ))}
            {target === 'dbsvc' && (
              <button
                disabled={!!busy[key(target, 'dep_down')]}
                onClick={() => fire(target, 'dep_down')}
              >
                Dependency Down
              </button>
            )}
          </div>
          <button className="fault-buttons clear-btn" onClick={() => clear(target)}>
            Clear faults
          </button>
        </div>
      ))}
    </div>
  )
}
