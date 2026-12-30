import { useEffect, useRef } from 'react'
import type { Route } from '../lib/api'
import { clock, routeLetter } from '../lib/format'
import { RiskBadge } from './RiskBadge'

interface Props {
  route: Route
  active: number | null
  onSelect: (index: number) => void
}

export function CheckpointTable({ route, active, onSelect }: Props) {
  const activeRow = useRef<HTMLTableRowElement>(null)
  useEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would take for a cleanup.
    activeRow.current?.scrollIntoView({ block: 'nearest' })
  }, [active])

  return (
    <section className="checkpoints">
      <h2>
        Route {routeLetter(route.rank)} checkpoints <span>{route.checkpoints.length}</span>
      </h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Checkpoint</th>
              <th scope="col">Risk</th>
              <th scope="col" className="number">
                Wind
                <small>mph</small>
              </th>
              <th scope="col" className="number">
                Rain
                <small>in/hr</small>
              </th>
              <th scope="col" className="number">
                Snow
                <small>in/hr</small>
              </th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((c, index) => (
              <tr
                key={c.mile}
                ref={index === active ? activeRow : undefined}
                className={index === active ? 'is-active' : undefined}
                onClick={() => onSelect(index)}
              >
                <td>
                  <button type="button">
                    Mile {Math.round(c.mile)}: {c.near}
                  </button>
                  <small>{clock(c.eta, c.timezone)}</small>
                </td>
                <td>
                  <RiskBadge level={c.risk} />
                </td>
                <td className="number">{c.wind_mph.toFixed(1)}</td>
                <td className="number">{c.rain_in_hr.toFixed(2)}</td>
                <td className="number">{c.snow_in_hr.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
