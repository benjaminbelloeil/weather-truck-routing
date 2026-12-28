import { useEffect, useState } from 'react'
import type { CSSProperties } from 'react'
import { clock } from '../lib/format'
import { RISK_LEVELS } from '../lib/risk'
import type { HeatLayer } from '../map/heatField'

const HOURS = 48
const HOURS_PER_SECOND = 4
const LAYERS: { value: HeatLayer | null; label: string }[] = [
  { value: 'overall', label: 'Overall risk' },
  { value: 'wind', label: 'Wind' },
  { value: 'rain', label: 'Rain' },
  { value: 'snow', label: 'Snow' },
  { value: null, label: 'Off' },
]

interface Props {
  departure: string
  timezone: string
  hour: number
  onHour: (update: (hour: number) => number) => void
  layer: HeatLayer | null
  onLayer: (layer: HeatLayer | null) => void
  loading: boolean
  error: string
  onRetry: () => void
}

/** Heatmap controls: 0-48 h slider with playback, condition switch and legend. */
export function ForecastBar(props: Props) {
  const { departure, timezone, hour, onHour, layer, onLayer, loading, error, onRetry } = props
  const [playing, setPlaying] = useState(false)

  useEffect(() => {
    if (!playing) return
    let frame = 0
    let previous: number | null = null
    const advance = (now: number) => {
      const elapsed = previous === null ? 0 : (now - previous) / 1000
      previous = now
      onHour((current) => (current + elapsed * HOURS_PER_SECOND) % HOURS)
      frame = requestAnimationFrame(advance)
    }
    frame = requestAnimationFrame(advance)
    return () => cancelAnimationFrame(frame)
  }, [playing, onHour])

  const label = clock(Date.parse(departure) + hour * 3600_000, timezone)
  return (
    <section className="forecast" aria-label="Weather heatmap">
      <div className="forecast-head">
        <button
          type="button"
          className="play"
          aria-label={playing ? 'Pause' : 'Play forecast'}
          onClick={() => setPlaying(!playing)}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <div className="forecast-time">
          <strong>+{Math.floor(hour)} h</strong>
          <span>{label}</span>
        </div>
        <div className="segments" role="group" aria-label="Heatmap condition">
          {LAYERS.map(({ value, label: name }) => (
            <label key={name}>
              <input
                type="radio"
                name="layer"
                checked={layer === value}
                onChange={() => onLayer(value)}
              />
              <span>{name}</span>
            </label>
          ))}
        </div>
      </div>
      <input
        type="range"
        min={0}
        max={HOURS}
        step={0.25}
        value={hour}
        aria-label="Hours after departure"
        aria-valuetext={`${Math.floor(hour)} hours after departure, ${label}`}
        style={{ '--progress': `${(hour / HOURS) * 100}%` } as CSSProperties}
        onChange={(event) => {
          const value = Number(event.target.value)
          setPlaying(false)
          onHour(() => value)
        }}
      />
      <div className="ticks" aria-hidden="true">
        {[0, 12, 24, 36, 48].map((tick) => (
          <span key={tick}>{tick ? `+${tick} h` : 'Departure'}</span>
        ))}
      </div>
      <div className="forecast-foot">
        <ul className="legend" aria-label="Risk levels">
          {RISK_LEVELS.map(({ label: name, color }) => (
            <li key={name}>
              <span className="dot" style={{ background: color }} />
              {name}
            </li>
          ))}
        </ul>
        {loading && <span role="status">Loading heatmap…</span>}
        {error && (
          <span role="alert" className="forecast-error">
            {error}{' '}
            <button type="button" className="link" onClick={onRetry}>
              Retry
            </button>
          </span>
        )}
      </div>
    </section>
  )
}
