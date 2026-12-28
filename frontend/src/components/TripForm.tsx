import { memo, useState } from 'react'
import type { FormEvent } from 'react'
import type { Place, TripRequest } from '../lib/api'
import { localInputValue, nextFullHour } from '../lib/format'
import { PlaceInput } from './PlaceInput'

const INTERVALS = [10, 25, 50]
const MAX_LOAD_LBS = 80_000
const BROWSER_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone

const EXAMPLE = {
  origin: { name: 'Denver, CO', lat: 39.7392, lon: -104.9847, timezone: 'America/Denver' },
  destination: { name: 'Chicago, IL', lat: 41.85, lon: -87.65, timezone: 'America/Chicago' },
}

interface Props {
  busy: boolean
  onSubmit: (request: TripRequest) => void
}

export const TripForm = memo(function TripForm({ busy, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null)
  const [destination, setDestination] = useState<Place | null>(null)
  const [departure, setDeparture] = useState<string | null>(null) // null: leave at the next hour
  const [load, setLoad] = useState('35000')
  const [interval, setInterval] = useState(25)
  const [attempted, setAttempted] = useState(false)

  const zone = origin?.timezone ?? BROWSER_ZONE
  const departureValue = departure ?? localInputValue(nextFullHour(), zone)

  const missing = !origin ? 'an origin' : !destination ? 'a destination' : null

  function submit(event: FormEvent) {
    event.preventDefault()
    setAttempted(true)
    if (!origin || !destination) return
    onSubmit({
      origin,
      destination,
      departure_local: departureValue,
      load_lbs: Number(load),
      interval_miles: interval,
    })
  }

  return (
    <form className="trip-form" onSubmit={submit}>
      <PlaceInput label="Origin" value={origin} onChange={setOrigin} />
      <PlaceInput label="Destination" value={destination} onChange={setDestination} />
      <div className="field-row">
        <div className="field">
          <label htmlFor="departure">
            Departure <span className="hint">{origin ? 'origin time' : 'local time'}</span>
          </label>
          <input
            id="departure"
            type="datetime-local"
            required
            value={departureValue}
            onChange={(event) => setDeparture(event.target.value)}
          />
        </div>
        <div className="field load">
          <label htmlFor="load">
            Load <span className="hint">lb</span>
          </label>
          <input
            id="load"
            type="number"
            inputMode="numeric"
            required
            min={0}
            max={MAX_LOAD_LBS}
            step="any"
            value={load}
            onChange={(event) => setLoad(event.target.value)}
          />
        </div>
      </div>
      <fieldset className="field">
        <legend>Check the weather every</legend>
        <div className="segments">
          {INTERVALS.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="interval"
                checked={interval === value}
                onChange={() => setInterval(value)}
              />
              <span>{value} miles</span>
            </label>
          ))}
        </div>
      </fieldset>
      {attempted && missing && (
        <p className="alert" role="alert">
          Choose {missing} from the suggestions.
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {busy ? 'Checking routes and weather…' : 'Find the safest route'}
      </button>
      {!origin && !destination && (
        <button
          type="button"
          className="link"
          onClick={() => {
            setOrigin(EXAMPLE.origin)
            setDestination(EXAMPLE.destination)
          }}
        >
          Use an example: Denver to Chicago
        </button>
      )}
    </form>
  )
})
