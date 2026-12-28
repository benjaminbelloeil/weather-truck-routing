export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  const hours = Math.floor(minutes / 60)
  return hours ? `${hours}h ${String(minutes % 60).padStart(2, '0')}m` : `${minutes}m`
}

const formatters = new Map<string, Intl.DateTimeFormat>()

/** "Tue 3:40 PM CST", in the given place's local time. */
export function clock(time: string | number, timeZone: string): string {
  let formatter = formatters.get(timeZone)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-US', {
      timeZone,
      weekday: 'short',
      hour: 'numeric',
      minute: '2-digit',
      timeZoneName: 'short',
    })
    formatters.set(timeZone, formatter)
  }
  return formatter.format(new Date(time)).replace(',', '')
}

/** A `datetime-local` value ("YYYY-MM-DDTHH:MM") for a moment as seen in a time zone. */
export function localInputValue(date: Date, timeZone: string): string {
  // Swedish formatting is ISO-like: "2026-01-31 08:00".
  return new Intl.DateTimeFormat('sv-SE', { timeZone, dateStyle: 'short', timeStyle: 'short' })
    .format(date)
    .replace(' ', 'T')
}

export function nextFullHour(): Date {
  const date = new Date()
  date.setUTCHours(date.getUTCHours() + 1, 0, 0, 0)
  return date
}

export const miles = (value: number) => `${Math.round(value).toLocaleString('en-US')}\u00a0mi`

export const routeLetter = (rank: number) => String.fromCharCode(64 + rank)
