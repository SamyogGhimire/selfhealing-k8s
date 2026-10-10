const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8088'

async function req(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  if (!res.ok) {
    throw new Error(`${options.method || 'GET'} ${path} -> HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  getStatus: () => req('/api/status'),
  getIncidents: (limit = 50) => req(`/api/incidents?limit=${limit}`),
  getPolicy: () => req('/api/policy'),
  setPolicy: (active) => req('/api/policy', { method: 'POST', body: JSON.stringify({ active }) }),
  getStats: () => req('/api/stats'),
  simulate: (fault_type, target) =>
    req('/api/simulate', { method: 'POST', body: JSON.stringify({ fault_type, target }) }),
  clearFaults: (target) =>
    req('/api/simulate/clear', { method: 'POST', body: JSON.stringify({ target }) })
}
