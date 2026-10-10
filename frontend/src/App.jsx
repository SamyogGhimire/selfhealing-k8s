import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import Header from './components/Header'
import ServiceTopology from './components/ServiceTopology'
import FaultInjectionPanel from './components/FaultInjectionPanel'
import IncidentTimeline from './components/IncidentTimeline'
import LearningPanel from './components/LearningPanel'

export default function App() {
  const [status, setStatus] = useState({ services: [], cluster_time: null })
  const [incidents, setIncidents] = useState([])
  const [policy, setPolicy] = useState('off')
  const [stats, setStats] = useState(null)
  const [error, setError] = useState(null)
  const pollRef = useRef(null)

  const pollAll = async () => {
    try {
      const [s, i, p, st] = await Promise.all([
        api.getStatus(),
        api.getIncidents(50),
        api.getPolicy(),
        api.getStats()
      ])
      setStatus(s)
      setIncidents(i)
      setPolicy(p.active)
      setStats(st)
      setError(null)
    } catch (e) {
      setError('backend unreachable, retrying...')
    }
  }

  useEffect(() => {
    pollAll()
    pollRef.current = setInterval(pollAll, 2000)
    return () => clearInterval(pollRef.current)
  }, [])

  const handleSetPolicy = async (p) => {
    try {
      await api.setPolicy(p)
      setPolicy(p)
    } catch (e) {
      console.error(e)
    }
  }

  return (
    <div className="app">
      <Header policy={policy} onSetPolicy={handleSetPolicy} clusterTime={status.cluster_time} />
      {error && <div className="banner-error">{error}</div>}

      <div className="section-title">Service Topology</div>
      <ServiceTopology services={status.services} />

      <div className="section-title">Fault Injection</div>
      <FaultInjectionPanel onFired={pollAll} />

      <div className="section-title">Incident Timeline</div>
      <IncidentTimeline incidents={incidents} />

      <div className="section-title">Adaptive Learning</div>
      <LearningPanel stats={stats} />
    </div>
  )
}
