import { useEffect, useId, useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { Place } from '../lib/api'
import { searchAddress, suggestPlaces } from '../lib/api'

interface Props {
  label: string
  value: Place | null
  onChange: (place: Place | null) => void
}

/**
 * City suggestions appear while typing. The last option searches for the text as a street
 * address, on request only, because the address service does not allow autocomplete.
 */
export function PlaceInput({ label, value, onChange }: Props) {
  const id = useId()
  const [text, setText] = useState<string | null>(null) // null: not editing, show `value`
  const [places, setPlaces] = useState<Place[]>([])
  const [active, setActive] = useState(0)
  const [message, setMessage] = useState('')
  const [addressFor, setAddressFor] = useState('') // query whose address results are shown
  const query = text?.trim() ?? ''
  const showingAddresses = addressFor !== '' && addressFor === query

  useEffect(() => {
    if (!query || showingAddresses) return
    const abort = new AbortController()
    const timer = setTimeout(async () => {
      try {
        setPlaces(await suggestPlaces(query, abort.signal))
        setActive(0)
      } catch {
        // Suggestions are a convenience; address search below still reports its errors.
      }
    }, 100)
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  }, [query, showingAddresses])

  const canSearch = query.length >= 3 && !showingAddresses
  const optionCount = places.length + (canSearch ? 1 : 0)
  const open = query !== '' && (optionCount > 0 || message !== '')

  function pick(place: Place) {
    onChange(place)
    setText(null)
    setPlaces([])
    setMessage('')
    setAddressFor('')
  }

  async function search() {
    setMessage('Searching…')
    try {
      const found = await searchAddress(query)
      setPlaces(found)
      setActive(0)
      setAddressFor(query)
      setMessage(found.length ? '' : 'No US address found. Try adding the city and state.')
    } catch (error) {
      setMessage((error as Error).message)
    }
  }

  const choose = (index: number) => (index < places.length ? pick(places[index]) : void search())

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'Escape') setText(null)
    if (!open || !optionCount) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const step = event.key === 'ArrowDown' ? 1 : optionCount - 1
      setActive((index) => (index + step) % optionCount)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      choose(active)
    }
  }

  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={open && optionCount ? `${id}-${active}` : undefined}
        autoComplete="off"
        placeholder="City or street address"
        value={text ?? value?.name ?? ''}
        onChange={(event) => {
          setText(event.target.value)
          setMessage('')
          if (!event.target.value.trim()) setPlaces([])
          if (value) onChange(null)
        }}
        onKeyDown={onKeyDown}
        onFocus={(event) => event.target.select()}
        onBlur={() => {
          // Typing a full city name and tabbing on should just work.
          const exact = places.find((p) => p.name.toLowerCase() === query.toLowerCase())
          if (exact) pick(exact)
        }}
      />
      {open && (
        <ul id={`${id}-list`} role="listbox" aria-label={label} className="options">
          {places.map((place, index) => (
            <li
              key={`${place.name}${place.lat}`}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(place)}
            >
              {place.name}
            </li>
          ))}
          {canSearch && (
            <li
              id={`${id}-${places.length}`}
              role="option"
              aria-selected={active === places.length}
              className="search-option"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => void search()}
            >
              Search address “{query}”
            </li>
          )}
          {message && (
            <li className="option-message" role="status">
              {message}
            </li>
          )}
        </ul>
      )}
    </div>
  )
}
