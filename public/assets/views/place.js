/** Pieces shared by the shortlist cards and the place detail view. */
import { formatLightPhase } from "../format.js";
import { describeWindow } from "../time.js";
import { formatDistance } from "../units.js";
export function isNumber(value) {
    return typeof value === "number" && Number.isFinite(value);
}
export function safeStringList(value) {
    return Array.isArray(value) && value.every((item) => typeof item === "string") ? value : [];
}
export function safeScoreBreakdown(item) {
    const value = item.score_breakdown;
    if (typeof value === "object" && value !== null) {
        const record = value;
        if (isNumber(record.light) && isNumber(record.weather) && isNumber(record.crowd) && isNumber(record.access)) {
            return { light: record.light, weather: record.weather, crowd: record.crowd, access: record.access };
        }
    }
    return { light: item.score, weather: item.score, crowd: item.score, access: item.score };
}
export function confidenceLabel(item) {
    return item.confidence === "high" || item.confidence === "low" ? item.confidence : "medium";
}
/** Text as a sentence that ends in punctuation, for joining with others. */
export function sentence(text) {
    const trimmed = text.trim();
    return trimmed === "" || /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`;
}
/** The engine prefixes advice with the place name ("Azaiba Beach Park: ..."). */
export function reasonText(item) {
    const prefix = `${item.location_name}:`;
    const advice = item.advice.startsWith(prefix) ? item.advice.slice(prefix.length).trim() : item.advice.trim();
    return sentence(advice === "" ? item.conditions_summary : advice.charAt(0).toUpperCase() + advice.slice(1));
}
export function directionsUrl(item) {
    return `https://www.openstreetmap.org/directions?to=${item.latitude}%2C${item.longitude}`;
}
export function mapUrl(item) {
    return `https://www.openstreetmap.org/?mlat=${item.latitude}&mlon=${item.longitude}#map=16/${item.latitude}/${item.longitude}`;
}
export function windowText(item, response, settings) {
    return describeWindow(item.best_window.start_utc, item.best_window.end_utc, settings, response.timezone);
}
export function hoursText(item) {
    const hours = typeof item.opening_hours === "string" ? item.opening_hours.trim() : "";
    return hours === ""
        ? { known: false, text: "Not listed on the map. Check locally before you go." }
        : { known: true, text: `${hours} (from OpenStreetMap, not verified)` };
}
/**
 * Only https images from the place's own map metadata are shown. Commons
 * file links are asked for a sized thumbnail instead of the original upload.
 */
export function photoSource(item, width) {
    if (typeof item.image_url !== "string")
        return null;
    let url;
    try {
        url = new URL(item.image_url);
    }
    catch {
        return null;
    }
    if (url.protocol !== "https:")
        return null;
    const commonsPrefix = "/wiki/Special:FilePath/";
    if (url.hostname === "commons.wikimedia.org" && url.pathname.startsWith(commonsPrefix)) {
        const file = url.pathname.slice(commonsPrefix.length);
        url.searchParams.set("width", String(width));
        return {
            src: url.toString(),
            credit: "Wikimedia Commons",
            creditUrl: `https://commons.wikimedia.org/wiki/File:${file}`,
        };
    }
    const sourcePage = safeHttpsUrl(item.image_source_url);
    return {
        src: url.toString(),
        credit: item.image_attribution ?? "OpenStreetMap image tag",
        creditUrl: sourcePage ?? url.toString(),
    };
}
function safeHttpsUrl(value) {
    if (typeof value !== "string")
        return null;
    try {
        const url = new URL(value);
        return url.protocol === "https:" ? url.toString() : null;
    }
    catch {
        return null;
    }
}
function cameraIcon() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "22");
    svg.setAttribute("height", "22");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.5");
    svg.setAttribute("aria-hidden", "true");
    const body = document.createElementNS("http://www.w3.org/2000/svg", "path");
    body.setAttribute("d", "M4 7.5h3l1.5-2h7l1.5 2h3v11H4z");
    const lens = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    lens.setAttribute("cx", "12");
    lens.setAttribute("cy", "13");
    lens.setAttribute("r", "3.5");
    svg.append(body, lens);
    return svg;
}
function missingPhoto(text) {
    const empty = document.createElement("div");
    empty.className = "photo__empty";
    const caption = document.createElement("span");
    caption.textContent = text;
    empty.append(cameraIcon(), caption);
    return empty;
}
/** A fixed-ratio photo slot: a real place photo with credit, or an honest empty state. */
export function buildPhoto(item, width, className) {
    const figure = document.createElement("figure");
    figure.className = `photo ${className}`;
    const source = photoSource(item, width);
    if (source === null) {
        figure.classList.add("photo--missing");
        figure.append(missingPhoto("No verified photo on the map"));
        return figure;
    }
    const image = document.createElement("img");
    image.src = source.src;
    image.alt = `Photo of ${item.location_name}`;
    image.loading = "lazy";
    image.decoding = "async";
    image.referrerPolicy = "no-referrer";
    image.width = width;
    image.height = Math.round((width * 3) / 4);
    const caption = document.createElement("figcaption");
    caption.className = "photo__credit";
    if (source.creditUrl !== null) {
        const link = document.createElement("a");
        link.href = source.creditUrl;
        link.target = "_blank";
        link.rel = "noreferrer";
        link.textContent = source.credit;
        caption.title = `Photo: ${source.credit}`;
        caption.append("Photo: ", link);
    }
    else {
        caption.textContent = `Photo: ${source.credit}`;
    }
    image.addEventListener("error", () => {
        figure.classList.add("photo--missing");
        figure.replaceChildren(missingPhoto("Photo could not load"));
    });
    figure.append(image, caption);
    return figure;
}
export function buildBreakdown(item) {
    const breakdown = safeScoreBreakdown(item);
    const rows = [
        ["Light", breakdown.light],
        ["Weather", breakdown.weather],
        ["Crowd", breakdown.crowd],
        ["Access", breakdown.access],
    ];
    const list = document.createElement("div");
    list.className = "score-breakdown";
    for (const [label, value] of rows) {
        const row = document.createElement("div");
        row.className = "score-breakdown__row";
        const rowLabel = document.createElement("span");
        rowLabel.textContent = label;
        const track = document.createElement("span");
        track.className = "score-breakdown__track";
        track.setAttribute("aria-hidden", "true");
        const fill = document.createElement("span");
        fill.className = "score-breakdown__fill";
        fill.style.width = `${Math.max(0, Math.min(100, value))}%`;
        const score = document.createElement("span");
        score.className = "score-breakdown__value";
        score.textContent = value.toFixed(0);
        track.appendChild(fill);
        row.append(rowLabel, track, score);
        list.appendChild(row);
    }
    return list;
}
export const SCORE_NOTE = "The Scout match is a 0–100 fit score for this activity, built from light, weather, crowd and access estimates. It is not a review rating or a probability.";
export function buildSources(item, response) {
    const sources = [
        response.demo_mode === true
            ? ["Demo plan", "bundled fallback"]
            : [
                Date.now() - new Date(response.generated_at).getTime() > 30 * 60000 ? "Saved weather" : "Live weather",
                "Open-Meteo",
            ],
        ["Map data", "OpenStreetMap"],
        ["Crowd estimate", "public tags"],
        ["Access estimate", "verify locally"],
    ];
    const list = document.createElement("ul");
    list.className = "place__sources";
    list.setAttribute("aria-label", `Sources for ${item.location_name}`);
    for (const [label, detail] of sources) {
        const row = document.createElement("li");
        const labelElement = document.createElement("span");
        labelElement.className = "place__source-label";
        labelElement.textContent = label;
        const detailElement = document.createElement("span");
        detailElement.className = "place__source-detail";
        detailElement.textContent = detail;
        row.append(labelElement, detailElement);
        list.appendChild(row);
    }
    return list;
}
export function buildCaveats(item) {
    const wrapper = document.createElement("div");
    if (item.permit_required) {
        const permit = document.createElement("p");
        permit.textContent = item.permit_notes ?? "A permit or fee may be required here.";
        wrapper.appendChild(permit);
    }
    const caveats = safeStringList(item.caveats);
    if (caveats.length > 0) {
        const list = document.createElement("ul");
        for (const caveat of caveats) {
            const entry = document.createElement("li");
            entry.textContent = caveat;
            list.appendChild(entry);
        }
        wrapper.appendChild(list);
    }
    else if (!item.permit_required) {
        const none = document.createElement("p");
        none.textContent = "Verify access and conditions locally.";
        wrapper.appendChild(none);
    }
    return wrapper;
}
export function reportFilename(item) {
    return `${item.location_name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/(^-|-$)/g, "") || "scout"}-report.md`;
}
export function buildReportText(item, response, settings) {
    const reasons = safeStringList(item.reason_tags);
    const caveats = safeStringList(item.caveats);
    const time = windowText(item, response, settings);
    const sourceNote = response.source_note ??
        (response.demo_mode === true
            ? "Bundled demo plan."
            : "Live recommendation from OpenStreetMap, Open-Meteo, and Scout scoring.");
    return [
        `# Scout Report: ${item.location_name}`,
        "",
        `Activity: ${response.intent}`,
        `Scout match: ${item.score}/100 (${confidenceLabel(item)} confidence; a fit score, not a rating)`,
        `Best window: ${time.primary}${time.device === null ? "" : ` (${time.device} on the device that made this report)`}`,
        `Light: ${formatLightPhase(item.light_phase)}`,
        `Distance: ${formatDistance(item.distance_miles, settings.units)}`,
        `Opening hours: ${hoursText(item).text}`,
        `Coordinates: ${item.latitude.toFixed(4)}, ${item.longitude.toFixed(4)}`,
        "",
        "## Conditions",
        item.conditions_summary,
        "",
        "## Why This Place",
        item.advice,
        "",
        reasons.length > 0 ? reasons.map((reason) => `- ${reason}`).join("\n") : "- No reason tags available.",
        "",
        "## Verify Before Leaving",
        caveats.length > 0 ? caveats.map((caveat) => `- ${caveat}`).join("\n") : "- Verify access and conditions locally.",
        "",
        "## Links",
        `- Map: ${mapUrl(item)}`,
        `- Directions: ${directionsUrl(item)}`,
        "",
        "## Source Note",
        sourceNote,
    ].join("\n");
}
export async function copyText(text) {
    if (navigator.clipboard !== undefined && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
    }
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "true");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    document.body.appendChild(textarea);
    textarea.select();
    const copied = document.execCommand("copy");
    textarea.remove();
    return copied;
}
export function downloadText(filename, text, type = "text/markdown;charset=utf-8") {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
/** A small "More" menu for actions that should not compete with the primary one. */
export function buildOverflowMenu(label, items) {
    const wrapper = document.createElement("div");
    wrapper.className = "overflow";
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "button button--quiet overflow__trigger";
    trigger.textContent = "More";
    trigger.setAttribute("aria-label", label);
    trigger.setAttribute("aria-haspopup", "menu");
    trigger.setAttribute("aria-expanded", "false");
    const menu = document.createElement("div");
    menu.className = "menu-popover overflow__menu";
    menu.setAttribute("role", "menu");
    menu.hidden = true;
    const close = () => {
        menu.hidden = true;
        trigger.setAttribute("aria-expanded", "false");
    };
    for (const item of items) {
        const entry = document.createElement("button");
        entry.type = "button";
        entry.setAttribute("role", "menuitem");
        entry.textContent = item.text;
        entry.addEventListener("click", (event) => {
            event.stopPropagation();
            close();
            item.onSelect();
            trigger.focus();
        });
        menu.append(entry);
    }
    trigger.addEventListener("click", (event) => {
        event.stopPropagation();
        const opening = menu.hidden;
        document.querySelectorAll(".overflow__menu").forEach((other) => {
            if (other !== menu)
                other.hidden = true;
        });
        menu.hidden = !opening;
        trigger.setAttribute("aria-expanded", String(opening));
        if (opening)
            menu.querySelector("[role=menuitem]")?.focus();
    });
    menu.addEventListener("keydown", (event) => {
        const entries = Array.from(menu.querySelectorAll("[role=menuitem]"));
        const index = entries.indexOf(document.activeElement);
        if (event.key === "Escape") {
            event.stopPropagation();
            close();
            trigger.focus();
        }
        else if (event.key === "ArrowDown") {
            event.preventDefault();
            entries[(index + 1) % entries.length]?.focus();
        }
        else if (event.key === "ArrowUp") {
            event.preventDefault();
            entries[(index - 1 + entries.length) % entries.length]?.focus();
        }
    });
    document.addEventListener("click", close);
    wrapper.append(trigger, menu);
    return wrapper;
}
export function lightLine(item, response, settings) {
    const line = document.createElement("p");
    line.className = `place__light place__light--${item.light_phase}`;
    const dot = document.createElement("span");
    dot.className = "light-dot";
    dot.setAttribute("aria-hidden", "true");
    const phase = document.createElement("span");
    phase.className = "place__light-phase";
    phase.textContent = formatLightPhase(item.light_phase);
    const time = windowText(item, response, settings);
    const window = document.createElement("span");
    window.className = "place__light-window";
    window.textContent = time.primary;
    line.append(dot, phase, window);
    if (time.device !== null) {
        const device = document.createElement("span");
        device.className = "place__light-device";
        device.textContent = `${time.device} your time`;
        line.append(device);
    }
    return line;
}
