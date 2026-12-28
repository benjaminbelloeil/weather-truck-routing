import type { Route } from '../lib/api'
import { clock, duration, miles, routeLetter } from '../lib/format'
import { RISK_LEVELS } from '../lib/risk'
import { RiskBadge } from './RiskBadge'

interface Props {
  route: Route
  recommended: boolean
  selected: boolean
  onSelect: () => void
}

export function RouteCard({ route, recommended, selected, onSelect }: Props) {
  // Worst first: that is what decides between routes.
  const breakdown = route.miles_by_risk
    .map((value, level) => ({ value, label: RISK_LEVELS[level].label }))
    .filter(({ value }) => value > 0)
    .reverse()
    .map(({ value, label }) => `${label} ${miles(value)}`)
    .join(' · ')

  return (
    <button
      type="button"
      className={`route-card${selected ? ' is-selected' : ''}`}
      aria-pressed={selected}
      onClick={onSelect}
    >
      <span className="route-top">
        <span className="route-letter">{routeLetter(route.rank)}</span>
        <strong>{duration(route.duration_seconds)}</strong>
        <span>{miles(route.miles)}</span>
        {recommended && <span className="tag">Recommended</span>}
      </span>
      {route.roads.length > 0 && (
        <span className="route-roads">via {route.roads.slice(0, 3).join(', ')}</span>
      )}
      <span className="risk-strip" aria-hidden="true">
        {route.checkpoints.map((c) => (
          <span
            key={c.mile}
            title={`Mile ${Math.round(c.mile)}: ${RISK_LEVELS[c.risk].label}`}
            style={{ flexGrow: c.covers.miles, background: RISK_LEVELS[c.risk].color }}
          />
        ))}
      </span>
      <span className="route-breakdown">{breakdown}</span>
      <span className="route-bottom">
        <span>
          Worst: <RiskBadge level={route.max_risk} />
        </span>
        <span>Avg risk {route.average_risk.toFixed(2)}</span>
        <span>Arrives {clock(route.arrival, route.arrival_timezone)}</span>
      </span>
    </button>
  )
}
