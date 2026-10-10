import {
  BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer
} from 'recharts'

const COLORS = ['#4fb3ff', '#38d996', '#e8b339', '#e8536a', '#b084f5', '#f58dc2']

function FaultTypeBarChart({ faultType, actions }) {
  const data = Object.entries(actions || {}).map(([action, v]) => ({
    action,
    avg_reward: v.avg_reward,
    pulls: v.pulls
  }))
  return (
    <div>
      <div className="sm-title">{faultType} (pulls: {data.reduce((s, d) => s + d.pulls, 0)})</div>
      <ResponsiveContainer width="100%" height={140}>
        <BarChart data={data} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1f2b3a" />
          <XAxis dataKey="action" tick={{ fontSize: 9, fill: '#7e94a8' }} interval={0} angle={-20} textAnchor="end" height={40} />
          <YAxis tick={{ fontSize: 10, fill: '#7e94a8' }} domain={[0, 1]} />
          <Tooltip contentStyle={{ background: '#121823', border: '1px solid #1f2b3a', fontSize: 12 }} />
          <Bar dataKey="avg_reward" fill="#4fb3ff" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function LearningPanel({ stats }) {
  const perFault = stats?.bandit?.per_fault_type || {}
  const curve = stats?.learning_curve || []

  const faultTypes = [...new Set(curve.map((p) => p.fault_type))]
  const byEpisode = {}
  curve.forEach((p) => {
    byEpisode[p.episode] = byEpisode[p.episode] || { episode: p.episode }
    byEpisode[p.episode][p.fault_type] = p.rolling_avg_reward
  })
  const lineData = Object.values(byEpisode).sort((a, b) => a.episode - b.episode)

  return (
    <div className="learning-grid">
      <div className="card">
        <div className="sm-title" style={{ marginBottom: 8 }}>avg reward per action, by diagnosed fault type</div>
        <div className="small-multiples">
          {Object.entries(perFault).map(([ft, v]) => (
            <FaultTypeBarChart key={ft} faultType={ft} actions={v.actions} />
          ))}
          {Object.keys(perFault).length === 0 && (
            <div className="incidents-empty">No bandit data yet.</div>
          )}
        </div>
      </div>
      <div className="card">
        <div className="sm-title" style={{ marginBottom: 8 }}>rolling avg reward over episodes</div>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={lineData} margin={{ top: 4, right: 10, left: -10, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1f2b3a" />
            <XAxis dataKey="episode" tick={{ fontSize: 10, fill: '#7e94a8' }} />
            <YAxis tick={{ fontSize: 10, fill: '#7e94a8' }} domain={[0, 1]} />
            <Tooltip contentStyle={{ background: '#121823', border: '1px solid #1f2b3a', fontSize: 12 }} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {faultTypes.map((ft, i) => (
              <Line
                key={ft}
                type="monotone"
                dataKey={ft}
                stroke={COLORS[i % COLORS.length]}
                dot={false}
                connectNulls
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
