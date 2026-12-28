export interface Place {
  name: string
  lat: number
  lon: number
  timezone: string
}

export interface TripRequest {
  origin: Place
  destination: Place
  /** Wall-clock time at the origin, "YYYY-MM-DDTHH:MM". */
  departure_local: string
  load_lbs: number
  interval_miles: number
}

export type LonLat = [number, number]
export type Condition = 'wind' | 'rain' | 'snow'

export interface Checkpoint {
  mile: number
  lat: number
  lon: number
  near: string
  eta: string
  timezone: string
  wind_mph: number
  gust_mph: number | null
  rain_in_hr: number
  snow_in_hr: number
  temperature_f: number | null
  risk: number
  drivers: Condition[]
  /** The stretch of road this checkpoint stands for. */
  covers: { miles: number; start_seconds: number; end_seconds: number; path: LonLat[] }
}

export interface Route {
  id: string
  rank: number
  roads: string[]
  miles: number
  duration_seconds: number
  arrival: string
  arrival_timezone: string
  max_risk: number
  average_risk: number
  /** Miles at each risk level, Low to No Travel. */
  miles_by_risk: number[]
  checkpoints: Checkpoint[]
}

export interface Trip {
  departure: string
  load_lbs: number
  interval_miles: number
  router: string
  notices: string[]
  recommendation: { route_id: string | null; reason: string }
  /** Best first. */
  routes: Route[]
}

export interface Heatmap {
  hours: number
  score_scale: number
  half_width_miles: number
  grid: {
    lat0: number
    lon0: number
    lat_step: number
    lon_step: number
    rows: number
    cols: number
  }
  /** [row, col] of each grid node that has data. */
  nodes: [number, number][]
  /** Per condition: node by node, hours 0..`hours`. */
  scores: Record<Condition, number[]>
}

/** An error the API explained in one readable sentence. */
class ApiError extends Error {
  /** Set when the server is out of weather quota: the requests it needs answered. */
  readonly weatherUrls?: string[]

  constructor(message: string, weatherUrls?: string[]) {
    super(message)
    this.weatherUrls = weatherUrls
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, init)
  } catch (error) {
    if (init?.signal?.aborted) throw error
    throw new Error('Could not reach the server. Check your connection and try again.')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) {
    const message = body?.error ?? 'Something went wrong on the server. Please try again.'
    throw new ApiError(message, body?.weather_urls)
  }
  return body
}

const post = <T>(path: string, body: unknown, signal: AbortSignal) =>
  request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })

/**
 * The weather API's free quota is per IP address, and on shared hosting other sites can use
 * up the server's. This browser has its own, so it then fetches the forecast on the server's
 * behalf and repeats the call. All risk calculations stay on the server.
 */
async function postWithWeather<T>(path: string, body: object, signal: AbortSignal): Promise<T> {
  try {
    return await post<T>(path, body, signal)
  } catch (error) {
    if (!(error instanceof ApiError) || !error.weatherUrls) throw error
    const weather = await Promise.all(error.weatherUrls.map((url) => fetchForecast(url, signal)))
    return post<T>(path, { ...body, weather }, signal)
  }
}

async function fetchForecast(url: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(url, { signal }).catch(() => null)
  if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
  if (response?.ok) return response.json()
  throw new Error(
    response?.status === 429
      ? 'The weather service is rate limiting us. Please wait a minute and retry.'
      : 'The weather service is not responding. Please try again shortly.',
  )
}

const findPlaces = (path: string, query: string, signal?: AbortSignal) =>
  request<{ places: Place[] }>(`places/${path}?q=${encodeURIComponent(query)}`, { signal }).then(
    (body) => body.places,
  )

export const suggestPlaces = (query: string, signal: AbortSignal) =>
  findPlaces('suggest', query, signal)

export const searchAddress = (query: string) => findPlaces('search', query)

export const planTrip = (trip: TripRequest, signal: AbortSignal) =>
  postWithWeather<Trip>('trips', trip, signal)

/** The corridor only needs the overall shape of each route, so long paths are thinned out. */
export function fetchHeatmap(trip: Trip, signal: AbortSignal) {
  const paths = trip.routes.map((route) => thin(routePath(route), 400))
  const body = { paths, departure: trip.departure, load_lbs: trip.load_lbs }
  return postWithWeather<Heatmap>('heatmap', body, signal)
}

export function routePath(route: Route): LonLat[] {
  // Consecutive stretches share an end point; keep it once.
  return route.checkpoints.flatMap((c, i) => (i ? c.covers.path.slice(1) : c.covers.path))
}

export function thin<T>(items: T[], max: number): T[] {
  if (items.length <= max) return items
  const step = (items.length - 1) / (max - 1)
  return Array.from({ length: max }, (_, i) => items[Math.round(i * step)])
}
