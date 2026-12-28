import type { Checkpoint } from '../lib/api'
import { clock } from '../lib/format'
import { RISK_LEVELS } from '../lib/risk'

function element(tag: string, className: string, text = '') {
  const node = document.createElement(tag)
  node.className = className
  node.textContent = text
  return node
}

/** Built with DOM nodes rather than an HTML string, so place names can't inject markup. */
export function checkpointPopup(checkpoint: Checkpoint): HTMLElement {
  const { label, color } = RISK_LEVELS[checkpoint.risk]
  const risk = element('div', 'popup-risk')
  const dot = element('span', 'dot')
  dot.style.background = color
  const cause = checkpoint.drivers.length ? ` (${checkpoint.drivers.join(' + ')})` : ''
  risk.append(dot, `${label} risk${cause}`)

  const facts = element('dl', 'popup-facts')
  const rows: [string, string | null][] = [
    ['ETA', clock(checkpoint.eta, checkpoint.timezone)],
    ['Wind', `${checkpoint.wind_mph.toFixed(1)} mph`],
    ['Gusts', checkpoint.gust_mph === null ? null : `${checkpoint.gust_mph.toFixed(1)} mph`],
    ['Rain', `${checkpoint.rain_in_hr.toFixed(2)} in/hr`],
    ['Snow', `${checkpoint.snow_in_hr.toFixed(2)} in/hr`],
    ['Temp', checkpoint.temperature_f === null ? null : `${checkpoint.temperature_f} °F`],
  ]
  for (const [name, value] of rows) {
    if (value) facts.append(element('dt', '', name), element('dd', '', value))
  }

  const root = element('div', 'popup')
  const title = `Mile ${Math.round(checkpoint.mile)} · ${checkpoint.near}`
  root.append(element('div', 'popup-title', title), risk, facts)
  return root
}
