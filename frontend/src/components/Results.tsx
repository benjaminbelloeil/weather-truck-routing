import { memo } from 'react'
import type { Route, Trip } from '../lib/api'
import { CheckpointTable } from './CheckpointTable'
import { RouteCard } from './RouteCard'

interface Props {
  trip: Trip
  selected: Route
  checkpoint: number | null
  onSelectRoute: (id: string) => void
  onSelectCheckpoint: (index: number) => void
}

/** Memoised, so that moving the forecast slider does not re-render the checkpoint table. */
export const Results = memo(function Results(props: Props) {
  const { trip, selected, checkpoint, onSelectRoute, onSelectCheckpoint } = props
  const recommendedId = trip.recommendation.route_id
  return (
    <div className="results">
      <div className={`verdict${recommendedId ? '' : ' is-blocked'}`} role="status">
        <strong>{recommendedId ? 'Take route A' : 'No safe route'}</strong>
        <p>{trip.recommendation.reason}</p>
      </div>
      {trip.notices.map((notice) => (
        <p key={notice} className="notice">
          {notice}
        </p>
      ))}
      <div className="route-list">
        {trip.routes.map((route) => (
          <RouteCard
            key={route.id}
            route={route}
            recommended={route.id === recommendedId}
            selected={route === selected}
            onSelect={() => onSelectRoute(route.id)}
          />
        ))}
      </div>
      <CheckpointTable route={selected} active={checkpoint} onSelect={onSelectCheckpoint} />
      <p className="footnote">
        Times are driving time only, without rest breaks. Routing by {trip.router}.
      </p>
    </div>
  )
})
