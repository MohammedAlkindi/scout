/**
 * Light windows are UTC instants. Scout shows them in the destination's time
 * zone (from the API's `timezone` field) because that is when the light
 * happens, and adds the device's time when the two differ. Responses saved
 * before the field existed fall back to the device zone, labelled as such.
 */
const zoneCache = new Map();
/** The IANA zone if this browser knows it, otherwise null. */
export function usableZone(zone) {
    if (typeof zone !== "string" || zone === "")
        return null;
    let known = zoneCache.get(zone);
    if (known === undefined) {
        try {
            new Intl.DateTimeFormat(undefined, { timeZone: zone });
            known = true;
        }
        catch {
            known = false;
        }
        zoneCache.set(zone, known);
    }
    return known ? zone : null;
}
export function deviceZone() {
    return Intl.DateTimeFormat().resolvedOptions().timeZone;
}
function clockOptions(settings, timeZone) {
    return settings.timeFormat === "24h"
        ? { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone }
        : { hour: "numeric", minute: "2-digit", hour12: true, timeZone };
}
function dayKey(date, timeZone) {
    return new Intl.DateTimeFormat("en-CA", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        timeZone,
    }).format(date);
}
function zoneAbbreviation(date, timeZone) {
    const part = new Intl.DateTimeFormat(undefined, {
        timeZoneName: "short",
        timeZone,
    })
        .formatToParts(date)
        .find((piece) => piece.type === "timeZoneName");
    return part?.value ?? timeZone;
}
function formatDay(date, timeZone) {
    return new Intl.DateTimeFormat(undefined, {
        weekday: "short",
        month: "short",
        day: "numeric",
        timeZone,
    }).format(date);
}
/** "Tue, Dec 1, 5:41 – 6:20 PM GMT+7" in the given zone. */
export function formatWindowIn(startUtc, endUtc, settings, timeZone) {
    const start = new Date(startUtc);
    const end = new Date(endUtc);
    const clock = new Intl.DateTimeFormat(undefined, clockOptions(settings, timeZone));
    const sameDay = dayKey(start, timeZone) === dayKey(end, timeZone);
    const startText = `${formatDay(start, timeZone)}, ${clock.format(start)}`;
    const endText = sameDay
        ? clock.format(end)
        : `${formatDay(end, timeZone)}, ${clock.format(end)}`;
    return `${startText} – ${endText} ${zoneAbbreviation(start, timeZone)}`;
}
export function describeWindow(startUtc, endUtc, settings, destinationZone, viewerZone = deviceZone()) {
    const zone = usableZone(destinationZone);
    if (zone === null) {
        return {
            primary: formatWindowIn(startUtc, endUtc, settings, viewerZone),
            device: null,
            destinationKnown: false,
        };
    }
    const primary = formatWindowIn(startUtc, endUtc, settings, zone);
    const device = formatWindowIn(startUtc, endUtc, settings, viewerZone);
    // Different zone names can share an offset (Asia/Dubai and Asia/Muscat).
    const sameClock = primary.slice(0, primary.lastIndexOf(" ")) ===
        device.slice(0, device.lastIndexOf(" "));
    return { primary, device: sameClock ? null : device, destinationKnown: true };
}
/** A short phrase naming the zone the shortlist times use. */
export function zoneNote(destinationZone) {
    const zone = usableZone(destinationZone);
    if (zone === null) {
        return `Times are in your time zone (${deviceZone()}); the destination's zone was not reported.`;
    }
    return `Times are local to the destination (${zone.replace(/_/g, " ")}).`;
}
