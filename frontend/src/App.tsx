import { useCallback, useState } from 'react'
import { ForecastBar } from './components/ForecastBar'
import { MapView } from './components/MapView'
import { Results } from './components/Results'
import { TripForm } from './components/TripForm'
import type { TripRequest } from './lib/api'
import type { HeatLayer } from './map/heatField'
import { useTrip } from './useTrip'

export default function App() {
  const { trip, timezone, planning, error, plan, heatmap, ...heatmapState } = useTrip()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [checkpoint, setCheckpoint] = useState<number | null>(null)
  const [layer, setLayer] = useState<HeatLayer | null>('overall')
  const [hour, setHour] = useState(0)

  // Until the driver picks one, show the best-ranked route.
  const selected = trip?.routes.find((route) => route.id === selectedId) ?? trip?.routes[0]

  const submit = useCallback(
    (request: TripRequest) => {
      setSelectedId(null)
      setCheckpoint(null)
      setHour(0)
      void plan(request)
    },
    [plan],
  )

  const selectRoute = useCallback((id: string) => {
    setSelectedId(id)
    setCheckpoint(null)
  }, [])

  return (
    <div className="app">
      <header className="planner">
        <h1>Weather-Aware Truck Routing</h1>
        <p>Compare routes by the weather you will meet on the way.</p>
        <TripForm busy={planning} onSubmit={submit} />
      </header>
      <main className="stage">
        <MapView
          trip={trip}
          heatmap={heatmap}
          selectedId={selected?.id ?? null}
          checkpoint={checkpoint}
          layer={layer}
          hour={hour}
          onSelectRoute={selectRoute}
          onSelectCheckpoint={setCheckpoint}
        />
        {trip && (
          <ForecastBar
            departure={trip.departure}
            timezone={timezone}
            hour={hour}
            onHour={setHour}
            layer={layer}
            onLayer={setLayer}
            loading={heatmapState.heatmapLoading}
            error={heatmapState.heatmapError}
            onRetry={heatmapState.retryHeatmap}
          />
        )}
      </main>
      {(planning || error || trip) && (
        <aside className="panel" aria-label="Routes">
          {planning && (
            <p className="progress" role="status">
              Finding routes and reading the forecast along each one…
            </p>
          )}
          {error && (
            <p className="alert" role="alert">
              {error}
            </p>
          )}
          {trip && selected && (
            <Results
              trip={trip}
              selected={selected}
              checkpoint={checkpoint}
              onSelectRoute={selectRoute}
              onSelectCheckpoint={setCheckpoint}
            />
          )}
        </aside>
      )}
    </div>
  )
}
