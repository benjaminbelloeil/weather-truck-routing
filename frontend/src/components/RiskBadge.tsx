import { RISK_LEVELS } from '../lib/risk'

export function RiskBadge({ level }: { level: number }) {
  const { label, color } = RISK_LEVELS[level]
  return (
    <span className="risk-badge">
      <span className="dot" style={{ background: color }} />
      {label}
    </span>
  )
}
