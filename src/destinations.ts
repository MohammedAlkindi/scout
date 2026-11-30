/**
 * Destination suggestions: a few curated anchors that work offline, merged
 * with live OpenStreetMap results from /api/destinations. Curated entries get
 * no special placement; they appear only when they match what was typed.
 */

export interface Destination {
  name: string;
  /** "State, Country" style context. Empty for countries. */
  region: string;
  /** City, Country, Region, County, Area, Street, Address or Place. */
  kind: string;
  latitude: number;
  longitude: number;
  /** Where the suggestion came from. */
  source: "curated" | "live" | "recent";
}

interface CuratedDestination extends Omit<Destination, "source"> {
  /** Other names people type for it. */
  aliases: readonly string[];
}

const CURATED: ReadonlyArray<CuratedDestination> = [
  { kind: "City", name: "Muscat", region: "Oman", latitude: 23.5793, longitude: 58.4025, aliases: ["oman", "masqat"] },
  { kind: "City", name: "Dubai", region: "United Arab Emirates", latitude: 25.2048, longitude: 55.2708, aliases: ["uae", "emirates"] },
  { kind: "City", name: "Salalah", region: "Oman", latitude: 17.0194, longitude: 54.0897, aliases: ["oman", "dhofar", "khareef"] },
  { kind: "City", name: "Doha", region: "Qatar", latitude: 25.2854, longitude: 51.531, aliases: ["qatar"] },
  { kind: "City", name: "London", region: "United Kingdom", latitude: 51.5072, longitude: -0.1276, aliases: ["uk", "england"] },
  { kind: "City", name: "Tokyo", region: "Japan", latitude: 35.6762, longitude: 139.6503, aliases: ["japan"] },
  { kind: "Country", name: "Oman", region: "Muscat", latitude: 23.5793, longitude: 58.4025, aliases: [] },
  { kind: "Country", name: "United Arab Emirates", region: "Dubai", latitude: 25.2048, longitude: 55.2708, aliases: ["uae", "emirates"] },
  { kind: "Country", name: "Japan", region: "Tokyo", latitude: 35.6762, longitude: 139.6503, aliases: [] },
  { kind: "Country", name: "South Africa", region: "Cape Town", latitude: -33.9249, longitude: 18.4241, aliases: ["cape town"] },
  { kind: "Place", name: "Yosemite Valley", region: "California, United States", latitude: 37.8651, longitude: -119.5383, aliases: ["yosemite", "national park"] },
  { kind: "Place", name: "Lake Louise", region: "Alberta, Canada", latitude: 51.4254, longitude: -116.1773, aliases: ["banff"] },
  { kind: "Place", name: "Oia", region: "Santorini, Greece", latitude: 36.4618, longitude: 25.3763, aliases: ["santorini"] },
];

export const MAX_SUGGESTIONS = 8;
/** Live lookups start at this length; Photon results are noise below it. */
export const LIVE_QUERY_MIN_LENGTH = 3;

export function destinationLabel(destination: Pick<Destination, "name" | "region" | "kind">): string {
  // Curated countries carry their anchor city as region; the label stays the country.
  if (destination.region === "" || destination.kind === "Country") return destination.name;
  return `${destination.name}, ${destination.region}`;
}

/** The first part of a label, for short titles ("Jakarta" from "Jakarta, Java, Indonesia"). */
export function shortPlaceName(label: string): string {
  return label.split(",")[0]?.trim() || label;
}

function normalise(text: string): string {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").trim().toLowerCase();
}

function curatedRank(destination: CuratedDestination, query: string): number | null {
  const name = normalise(destination.name);
  if (name === query) return 0;
  if (name.startsWith(query)) return 1;
  if (name.split(/\s+/).some((word) => word.startsWith(query))) return 2;
  if (destination.aliases.some((alias) => normalise(alias).startsWith(query))) return 3;
  if (normalise(destination.region).startsWith(query)) return 4;
  return null;
}

export function curatedMatches(query: string): Destination[] {
  const needle = normalise(query);
  if (needle.length === 0) return [];
  return CURATED.map((destination) => ({ destination, rank: curatedRank(destination, needle) }))
    .filter((entry): entry is { destination: CuratedDestination; rank: number } => entry.rank !== null)
    .sort((left, right) => left.rank - right.rank)
    .map(({ destination }) => ({
      name: destination.name,
      region: destination.region,
      kind: destination.kind,
      latitude: destination.latitude,
      longitude: destination.longitude,
      source: "curated" as const,
    }));
}

function distanceKm(a: Destination, b: Destination): number {
  const radians = Math.PI / 180;
  const dLat = (b.latitude - a.latitude) * radians;
  const dLng = (b.longitude - a.longitude) * radians;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a.latitude * radians) * Math.cos(b.latitude * radians) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

function sameDestination(a: Destination, b: Destination): boolean {
  return normalise(a.name) === normalise(b.name) && distanceKm(a, b) < 30;
}

/** Curated matches first, then live results that are not the same place. */
export function mergeDestinations(curated: Destination[], live: Destination[]): Destination[] {
  const merged: Destination[] = [...curated];
  for (const candidate of live) {
    if (!merged.some((existing) => sameDestination(existing, candidate))) merged.push(candidate);
  }
  return merged.slice(0, MAX_SUGGESTIONS);
}

function isLiveDestination(value: unknown): value is Omit<Destination, "source"> {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    typeof record.name === "string" &&
    typeof record.region === "string" &&
    typeof record.kind === "string" &&
    typeof record.latitude === "number" &&
    Number.isFinite(record.latitude) &&
    typeof record.longitude === "number" &&
    Number.isFinite(record.longitude)
  );
}

export class DestinationSearchError extends Error {}

export async function fetchLiveDestinations(query: string, signal: AbortSignal): Promise<Destination[]> {
  let response: Response;
  try {
    response = await fetch(`/api/destinations?q=${encodeURIComponent(query)}`, { signal });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new DestinationSearchError("Live search is offline.");
  }
  if (!response.ok) throw new DestinationSearchError("Live search is unavailable.");
  const body: unknown = await response.json();
  if (!Array.isArray(body)) throw new DestinationSearchError("Live search is unavailable.");
  return body.filter(isLiveDestination).map((destination) => ({
    name: destination.name,
    region: destination.region,
    kind: destination.kind,
    latitude: destination.latitude,
    longitude: destination.longitude,
    source: "live" as const,
  }));
}

/** Broad results put the search point at a country's or region's centre. */
export function isBroadArea(destination: Pick<Destination, "kind" | "source">): boolean {
  return destination.source !== "curated" && ["Country", "Region", "County"].includes(destination.kind);
}
