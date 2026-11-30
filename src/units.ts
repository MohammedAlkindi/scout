import type { Units } from "./types.js";

/**
 * The API takes radius in miles (`radius_miles`). Metric users see and type
 * kilometres; conversion happens only at this boundary.
 */
export const KM_PER_MILE = 1.609344;
export const MIN_RADIUS_MILES = 1;
export const MAX_RADIUS_MILES = 50;

export function radiusUnitLabel(units: Units): "km" | "mi" {
  return units === "metric" ? "km" : "mi";
}

/** Whole-number bounds for a radius input in the user's units. */
export function radiusBounds(units: Units): { min: number; max: number } {
  return units === "metric"
    ? {
        min: Math.ceil(MIN_RADIUS_MILES * KM_PER_MILE),
        max: Math.floor(MAX_RADIUS_MILES * KM_PER_MILE),
      }
    : { min: MIN_RADIUS_MILES, max: MAX_RADIUS_MILES };
}

/** A radius in miles, shown as a whole number in the user's units. */
export function radiusForDisplay(miles: number, units: Units): number {
  return Math.round(units === "metric" ? miles * KM_PER_MILE : miles);
}

/** A radius typed in the user's units, as miles for the API. */
export function radiusToMiles(value: number, units: Units): number {
  const miles = units === "metric" ? value / KM_PER_MILE : value;
  const clamped = Math.min(MAX_RADIUS_MILES, Math.max(MIN_RADIUS_MILES, miles));
  return Math.round(clamped * 100) / 100;
}

export function formatDistance(miles: number, units: Units): string {
  return units === "metric"
    ? `${(miles * KM_PER_MILE).toFixed(1)} km`
    : `${miles.toFixed(1)} mi`;
}
