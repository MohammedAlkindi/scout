import { describeWindow } from "../time.js";
import { formatDistance } from "../units.js";
import { buildBreakdown, buildCaveats, buildOverflowMenu, buildPhoto, buildReportText, buildSources, confidenceLabel, copyText, directionsUrl, downloadText, hoursText, mapUrl, reasonText, reportFilename, SCORE_NOTE, sentence, } from "./place.js";
const CHECKS = [
    ["access", "Confirm access, opening hours and any permits"],
    ["route", "Check the actual route, parking and travel time"],
    ["weather", "Recheck weather before leaving"],
    ["gear", "Pack batteries, storage and the kit for this shoot"],
];
export function placeKey(item) {
    return `${item.latitude},${item.longitude}`;
}
export function readFieldPlan(value) {
    const empty = { placeKey: "", notes: "", checks: [] };
    if (typeof value !== "object" || value === null)
        return empty;
    const plan = value;
    return {
        placeKey: typeof plan.placeKey === "string" ? plan.placeKey : "",
        notes: typeof plan.notes === "string" ? plan.notes.slice(0, 2000) : "",
        checks: Array.isArray(plan.checks)
            ? plan.checks.filter((key) => typeof key === "string" && CHECKS.some(([id]) => id === key))
            : [],
    };
}
function escapeCalendar(value) {
    const slash = String.fromCharCode(92);
    return value
        .split(slash)
        .join(slash + slash)
        .split(String.fromCharCode(13))
        .join("")
        .split(String.fromCharCode(10))
        .join(slash + "n")
        .split(";")
        .join(slash + ";")
        .split(",")
        .join(slash + ",");
}
function foldLine(line) {
    const encoder = new TextEncoder();
    let part = "";
    let bytes = 0;
    const parts = [];
    for (const character of line) {
        const size = encoder.encode(character).length;
        if (bytes + size > 74) {
            parts.push(part);
            part = " ";
            bytes = 1;
        }
        part += character;
        bytes += size;
    }
    parts.push(part);
    return parts.join("\r\n");
}
export function calendarFile(item, response, notes) {
    const stamp = (value) => new Date(value).toISOString().slice(0, 19).replace(/[-:]/g, "") + "Z";
    const lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Scout//Field Plan//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        `UID:scout-${item.latitude}-${item.longitude}-${stamp(item.best_window.start_utc)}@scoutphotography.vercel.app`,
        `DTSTAMP:${stamp(response.generated_at)}`,
        `DTSTART:${stamp(item.best_window.start_utc)}`,
        `DTEND:${stamp(item.best_window.end_utc)}`,
        `SUMMARY:${escapeCalendar(`Scout: ${item.location_name}`)}`,
        `LOCATION:${escapeCalendar(`${item.location_name} (${item.latitude}, ${item.longitude})`)}`,
        `DESCRIPTION:${escapeCalendar(`${item.conditions_summary}\n${response.source_note ?? "Map and weather estimates; verify locally."}\n${notes}\nConfirm access and travel time separately. Calendar time is the light window, not a departure time.`)}`,
        `GEO:${item.latitude};${item.longitude}`,
        "END:VEVENT",
        "END:VCALENDAR",
    ];
    return lines.map(foldLine).join("\r\n") + "\r\n";
}
function download(content, filename, type) {
    downloadText(filename, content, type);
}
export function renderFieldPlan(root, item, response, settings, initial, onChange, onBack) {
    let plan = {
        ...initial,
        placeKey: placeKey(item),
        checks: [...initial.checks],
    };
    root.textContent = "";
    root.className = "field-plan";
    root.id = "field-plan";
    root.setAttribute("aria-label", "Your field plan");
    const back = document.createElement("button");
    back.type = "button";
    back.className = "text-button back-link";
    back.textContent = "← Back to shortlist";
    back.addEventListener("click", onBack);
    const hero = document.createElement("div");
    hero.className = "plan-hero";
    const header = document.createElement("header");
    header.className = "view-header plan-header";
    const name = document.createElement("h1");
    name.textContent = item.location_name;
    name.tabIndex = -1;
    const meta = document.createElement("p");
    meta.className = "place__meta";
    for (const text of [
        item.terrain_type,
        formatDistance(item.distance_miles, settings.units),
        `Scout match ${item.score}/100`,
        `${confidenceLabel(item)} confidence`,
    ]) {
        const part = document.createElement("span");
        part.textContent = text;
        meta.appendChild(part);
    }
    const time = document.createElement("p");
    time.className = "plan-window";
    const windowText = describeWindow(item.best_window.start_utc, item.best_window.end_utc, settings, response.timezone);
    time.textContent = windowText.primary;
    const deviceTime = document.createElement("p");
    deviceTime.className = "plan-window__device muted small";
    deviceTime.textContent = windowText.destinationKnown
        ? windowText.device === null
            ? "Same clock time as this device."
            : `${windowText.device} on this device.`
        : "Shown in this device's time zone; the destination's zone was not reported.";
    const context = document.createElement("p");
    context.className = "lede";
    context.textContent = `${reasonText(item)} ${sentence(item.conditions_summary)} This is the light window only; add time to travel and set up.`;
    header.append(name, meta, time, deviceTime, context);
    const actions = document.createElement("div");
    actions.className = "plan-actions";
    const directions = document.createElement("a");
    directions.className = "button button--primary";
    directions.textContent = "Get directions";
    directions.href = directionsUrl(item);
    directions.target = "_blank";
    directions.rel = "noreferrer";
    const calendar = document.createElement("button");
    calendar.type = "button";
    calendar.className = "button";
    calendar.textContent = "Add light window to calendar";
    calendar.disabled = new Date(item.best_window.end_utc).getTime() < Date.now();
    if (calendar.disabled)
        calendar.title =
            "This light window has passed. Refresh the scout for a new window.";
    calendar.addEventListener("click", () => download(calendarFile(item, response, plan.notes), "scout-light-window.ics", "text/calendar;charset=utf-8"));
    const exportBrief = document.createElement("button");
    exportBrief.type = "button";
    exportBrief.className = "button";
    exportBrief.textContent = "Download field brief";
    exportBrief.addEventListener("click", () => {
        const checks = CHECKS.map(([id, label]) => `- [${plan.checks.includes(id) ? "x" : " "}] ${label}`).join("\n");
        const deviceNote = windowText.device === null ? "" : ` (${windowText.device} on the device that made this brief)`;
        download([
            "# Scout field brief",
            "",
            item.location_name,
            `Light window: ${windowText.primary}${deviceNote}`,
            `Opening hours: ${hoursText(item).text}`,
            `Coordinates: ${item.latitude}, ${item.longitude}`,
            context.textContent ?? "",
            "",
            response.source_note ?? "OpenStreetMap and Open-Meteo; verify locally.",
            "",
            "## Before you go",
            checks,
            "",
            "## Shoot notes",
            plan.notes || "No notes yet.",
            "",
            `Directions: ${directions.href}`,
            "",
        ].join("\n"), "scout-field-brief.md", "text/markdown;charset=utf-8");
    });
    const actionStatus = document.createElement("span");
    actionStatus.className = "status small";
    actionStatus.setAttribute("role", "status");
    const more = buildOverflowMenu(`More actions for ${item.location_name}`, [
        {
            text: "Copy report",
            onSelect: () => {
                void copyText(buildReportText(item, response, settings))
                    .then((copied) => {
                    actionStatus.textContent = copied ? "Report copied" : "Copy unavailable. Download instead.";
                })
                    .catch(() => {
                    actionStatus.textContent = "Copy unavailable. Download instead.";
                });
            },
        },
        {
            text: "Download report",
            onSelect: () => {
                downloadText(reportFilename(item), buildReportText(item, response, settings));
                actionStatus.textContent = "Report downloaded";
            },
        },
    ]);
    actions.append(directions, calendar, exportBrief, more, actionStatus);
    header.append(actions);
    hero.append(header, buildPhoto(item, 960, "plan-photo"));
    const facts = document.createElement("dl");
    facts.className = "plan-facts";
    const hours = hoursText(item);
    const location = document.createElement("a");
    location.className = "text-link";
    location.href = mapUrl(item);
    location.target = "_blank";
    location.rel = "noreferrer";
    location.textContent = `${item.latitude.toFixed(4)}, ${item.longitude.toFixed(4)}`;
    const rows = [
        ["Location", location],
        ["Opening hours", hours.text],
        ["Permit", item.permit_required ? (item.permit_notes ?? "May be required") : "None flagged on the map"],
    ];
    for (const [term, value] of rows) {
        const row = document.createElement("div");
        const dt = document.createElement("dt");
        dt.textContent = term;
        const dd = document.createElement("dd");
        if (typeof value === "string")
            dd.textContent = value;
        else
            dd.append(value);
        if (term === "Opening hours" && !hours.known)
            dd.className = "muted";
        row.append(dt, dd);
        facts.append(row);
    }
    const verify = document.createElement("section");
    verify.className = "plan-verify";
    const verifyTitle = document.createElement("h2");
    verifyTitle.textContent = "What to verify";
    verify.append(verifyTitle, buildCaveats(item));
    const evidence = document.createElement("details");
    evidence.className = "place__details";
    const evidenceTitle = document.createElement("summary");
    evidenceTitle.textContent = "Why this score";
    const note = document.createElement("p");
    note.className = "muted small";
    note.textContent = SCORE_NOTE;
    evidence.append(evidenceTitle, buildBreakdown(item), note, buildSources(item, response));
    const grid = document.createElement("div");
    grid.className = "plan-grid";
    const checklist = document.createElement("fieldset");
    checklist.className = "plan-checklist";
    const legend = document.createElement("legend");
    legend.textContent = "Before you go";
    checklist.append(legend);
    const status = document.createElement("p");
    status.className = "status";
    status.setAttribute("role", "status");
    const save = () => {
        try {
            onChange(plan);
            status.textContent = "Saved on this device";
        }
        catch {
            status.textContent =
                "Couldn’t save locally. Download your brief to keep a copy.";
        }
    };
    for (const [id, text] of CHECKS) {
        const label = document.createElement("label");
        label.className = "check-row";
        const check = document.createElement("input");
        check.type = "checkbox";
        check.checked = plan.checks.includes(id);
        check.addEventListener("change", () => {
            plan = {
                ...plan,
                checks: check.checked
                    ? [...plan.checks, id]
                    : plan.checks.filter((key) => key !== id),
            };
            save();
        });
        const caption = document.createElement("span");
        caption.textContent = text;
        label.append(check, caption);
        checklist.append(label);
    }
    const notesLabel = document.createElement("label");
    notesLabel.className = "field";
    const notesTitle = document.createElement("span");
    notesTitle.className = "field__label";
    notesTitle.textContent = "Shoot notes";
    const notes = document.createElement("textarea");
    notes.name = "shoot-notes";
    notes.className = "input";
    notes.maxLength = 2000;
    notes.rows = 6;
    notes.placeholder = "Composition, gear or a backup idea…";
    notes.value = plan.notes;
    notes.addEventListener("input", () => {
        plan = { ...plan, notes: notes.value };
        save();
    });
    notesLabel.append(notesTitle, notes);
    grid.append(checklist, notesLabel);
    const privacy = document.createElement("p");
    privacy.className = "muted small";
    privacy.textContent =
        "Notes stay on this device and are left out of share links. Choosing another place resets the checklist.";
    root.append(back, hero, facts, verify, evidence, grid, privacy, status);
}
