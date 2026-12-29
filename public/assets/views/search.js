import { ApiRequestError } from "../api.js";
import { ACTIVITY_GROUPS, activityForIntent, matchActivities } from "../activities.js";
import { curatedMatches, destinationLabel, fetchLiveDestinations, isBroadArea, LIVE_QUERY_MIN_LENGTH, mergeDestinations, shortPlaceName, } from "../destinations.js";
import { radiusBounds, radiusForDisplay, radiusToMiles, radiusUnitLabel } from "../units.js";
import { createCombobox } from "./combobox.js";
const TRAVEL_STYLES = [
    ["photographer", "Photography"],
    ["sightseeing", "Sightseeing"],
    ["family", "Family outing"],
    ["budget", "Low cost"],
    ["accessible", "Easier access"],
];
const LOCATION_PENDING = "Location pending";
/** How long a search runs before the page says the map service is slow. */
const SLOW_SEARCH_MS = 8000;
/** Live results by normalised query, kept for the page's lifetime. */
const liveCache = new Map();
function describeGeolocationError(error) {
    switch (error.code) {
        case error.PERMISSION_DENIED:
            return "Location access was denied. Search for a place instead, or allow location access in your browser settings.";
        case error.TIMEOUT:
            return "Finding your location timed out. Try again or search for a place.";
        default:
            return "Your location is unavailable right now. Search for a place instead.";
    }
}
function parseCoordinate(value) {
    if (value.trim() === "")
        return null;
    const parsed = Number(value.trim());
    return Number.isFinite(parsed) ? parsed : null;
}
function labelled(text, control) {
    const label = document.createElement("label");
    label.className = "field";
    const caption = document.createElement("span");
    caption.className = "field__label";
    caption.textContent = text;
    label.append(caption, control);
    return label;
}
function locationIcon() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("width", "14");
    svg.setAttribute("height", "14");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.5");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2");
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", "8");
    circle.setAttribute("cy", "8");
    circle.setAttribute("r", "4");
    svg.append(path, circle);
    return svg;
}
export function renderSearch(root, session, settings, recent, handlers) {
    let destination = session.location.label === LOCATION_PENDING ? null : { ...session.location };
    let destinationIsBroad = false;
    let activity = activityForIntent(session.intent) ?? null;
    let liveQuery = "";
    let liveState = "idle";
    let liveTimer;
    let liveController = null;
    let submitting = false;
    let recovery = null;
    const header = document.createElement("header");
    header.className = "hero";
    const heading = document.createElement("h1");
    heading.textContent = "Find your next shot.";
    heading.tabIndex = -1;
    const lede = document.createElement("p");
    lede.className = "lede";
    lede.textContent =
        "Discover photography locations based on light, weather and real-world conditions.";
    header.append(heading, lede);
    const form = document.createElement("form");
    form.className = "scout-form";
    form.noValidate = true;
    form.setAttribute("aria-label", "New scout");
    // Destination ------------------------------------------------------------
    const normalisedQuery = (query) => query.trim().toLowerCase();
    function destinationOptions(query) {
        const needle = normalisedQuery(query);
        if (needle === "") {
            return recent.map((location, index) => ({
                id: `recent-${index}`,
                label: shortPlaceName(location.label),
                detail: location.label.includes(",")
                    ? location.label.slice(location.label.indexOf(",") + 1).trim()
                    : undefined,
                badge: "Recent",
                group: "Recent",
                inputText: location.label,
                value: {
                    name: location.label,
                    region: "",
                    kind: "Recent",
                    latitude: location.lat,
                    longitude: location.lng,
                    source: "recent",
                },
            }));
        }
        const live = liveCache.get(needle) ?? [];
        return mergeDestinations(curatedMatches(needle), live).map((place, index) => ({
            id: `destination-${index}`,
            label: place.name,
            detail: place.source === "curated" && place.kind === "Country"
                ? `Starts from ${place.region}`
                : place.region || undefined,
            badge: place.kind,
            inputText: destinationLabel(place),
            value: place,
        }));
    }
    function destinationMessage(query, count) {
        const needle = normalisedQuery(query);
        if (needle === "")
            return null;
        if (liveQuery === needle && liveState === "loading")
            return "Searching OpenStreetMap…";
        if (liveQuery === needle && liveState === "error") {
            return count > 0
                ? "Live search is unavailable; showing saved suggestions only."
                : "Live search is unavailable. Use your location or enter coordinates under Advanced options.";
        }
        if (count > 0)
            return null;
        if (needle.length < LIVE_QUERY_MIN_LENGTH)
            return "Keep typing to search more places.";
        if (!liveCache.has(needle))
            return "Searching OpenStreetMap…";
        return "No places found. Try a nearby city, or enter coordinates under Advanced options.";
    }
    function startLiveSearch(query) {
        window.clearTimeout(liveTimer);
        liveController?.abort();
        const needle = normalisedQuery(query);
        liveQuery = needle;
        if (needle.length < LIVE_QUERY_MIN_LENGTH || liveCache.has(needle)) {
            liveState = "idle";
            return;
        }
        liveState = "loading";
        liveTimer = window.setTimeout(() => {
            const controller = new AbortController();
            liveController = controller;
            fetchLiveDestinations(needle, controller.signal)
                .then((places) => {
                liveCache.set(needle, places);
                if (liveQuery !== needle)
                    return;
                liveState = "idle";
                destinationBox.refresh();
            })
                .catch(() => {
                if (controller.signal.aborted || liveQuery !== needle)
                    return;
                liveState = "error";
                destinationBox.refresh();
            });
        }, 250);
    }
    const destinationNote = document.createElement("p");
    destinationNote.className = "field__hint";
    destinationNote.setAttribute("role", "status");
    function showDestinationNote() {
        destinationNote.textContent = destinationIsBroad
            ? "This searches around the centre of a large area. Choose a city or landmark for closer results."
            : "";
        destinationNote.hidden = !destinationIsBroad;
    }
    const destinationBox = createCombobox({
        id: "destination",
        label: "Destination",
        placeholder: "Where are you shooting?",
        options: destinationOptions,
        message: destinationMessage,
        openOnFocus: recent.length > 0,
        onInput: (query) => {
            destination = null;
            destinationIsBroad = false;
            showDestinationNote();
            startLiveSearch(query);
        },
        onSelect: (option) => {
            const place = option.value;
            destination = {
                lat: place.latitude,
                lng: place.longitude,
                label: option.inputText ?? destinationLabel(place),
            };
            destinationIsBroad = isBroadArea(place);
            showDestinationNote();
            if (activity === null)
                activityBox.focusQuietly();
        },
    });
    if (destination !== null)
        destinationBox.setText(destination.label);
    const locate = document.createElement("button");
    locate.type = "button";
    locate.className = "text-button text-button--icon";
    locate.append(locationIcon(), document.createTextNode("Use my location"));
    const destinationActions = document.createElement("div");
    destinationActions.className = "field__actions";
    destinationActions.append(locate);
    destinationBox.field.append(destinationActions, destinationNote);
    showDestinationNote();
    if (!("geolocation" in navigator))
        locate.hidden = true;
    locate.addEventListener("click", () => {
        locate.disabled = true;
        destinationBox.setError(null);
        destinationNote.hidden = false;
        destinationNote.textContent = "Finding your location…";
        navigator.geolocation.getCurrentPosition((position) => {
            locate.disabled = false;
            destination = {
                lat: position.coords.latitude,
                lng: position.coords.longitude,
                label: "Current location",
            };
            destinationIsBroad = false;
            destinationBox.setText("Current location");
            showDestinationNote();
            if (activity === null)
                activityBox.focusQuietly();
        }, (error) => {
            locate.disabled = false;
            showDestinationNote();
            destinationBox.setError(describeGeolocationError(error));
        }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 });
    });
    // Activity ---------------------------------------------------------------
    const activityBox = createCombobox({
        id: "activity",
        label: "Activity",
        placeholder: "What are you shooting?",
        openOnFocus: true,
        selectedId: () => activity?.id ?? null,
        options: (query) => {
            const browsing = query.trim() === "" || (activity !== null && query === activity.label);
            const matches = browsing ? matchActivities("") : matchActivities(query);
            // Groups holding the activity types chosen in settings come first.
            const preferred = (group) => matches.some((item) => item.group === group && settings.activityTypes.includes(item.shotType)) ? 0 : 1;
            const groups = [...ACTIVITY_GROUPS].sort((left, right) => preferred(left) - preferred(right));
            const ordered = browsing
                ? groups.flatMap((group) => matches.filter((item) => item.group === group))
                : matches;
            return ordered.map((item) => ({
                id: item.id,
                label: item.label,
                detail: item.description,
                group: browsing ? item.group : undefined,
                value: item,
            }));
        },
        message: (_query, count) => count === 0 ? "No activity matches. Try portrait, sunset, hiking, wildlife, city or night." : null,
        onInput: () => {
            activity = null;
        },
        onSelect: (option) => {
            activity = option.value;
        },
    });
    if (activity !== null)
        activityBox.setText(activity.label);
    // Advanced options -------------------------------------------------------
    const advanced = document.createElement("details");
    advanced.className = "advanced";
    const advancedSummary = document.createElement("summary");
    const advancedTitle = document.createElement("span");
    advancedTitle.textContent = "Advanced options";
    const advancedState = document.createElement("span");
    advancedState.className = "advanced__state";
    advancedSummary.append(advancedTitle, advancedState);
    const unit = radiusUnitLabel(settings.units);
    const bounds = radiusBounds(settings.units);
    const radius = document.createElement("input");
    radius.type = "number";
    radius.name = "radius";
    radius.className = "input";
    radius.inputMode = "numeric";
    radius.min = String(bounds.min);
    radius.max = String(bounds.max);
    radius.required = true;
    radius.autocomplete = "off";
    radius.value = String(radiusForDisplay(session.searchRadiusMiles ?? settings.radiusMiles, settings.units));
    const style = document.createElement("select");
    style.name = "travel-style";
    style.className = "input";
    for (const [value, text] of TRAVEL_STYLES) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = text;
        style.append(option);
    }
    style.value = session.travelStyle ?? "photographer";
    function describeAdvanced() {
        const styleLabel = TRAVEL_STYLES.find(([value]) => value === style.value)?.[1] ?? "";
        advancedState.textContent = `${radius.value || "?"} ${unit} radius · ${styleLabel}`;
    }
    radius.addEventListener("input", describeAdvanced);
    style.addEventListener("change", describeAdvanced);
    describeAdvanced();
    const optionsRow = document.createElement("div");
    optionsRow.className = "advanced__row";
    optionsRow.append(labelled(`Search radius (${unit})`, radius), labelled("Prioritize", style));
    const coordinates = document.createElement("fieldset");
    coordinates.className = "advanced__coordinates";
    const legend = document.createElement("legend");
    legend.className = "field__label";
    legend.textContent = "Exact coordinates";
    const latInput = document.createElement("input");
    latInput.className = "input data";
    latInput.inputMode = "decimal";
    latInput.placeholder = "37.7749";
    latInput.autocomplete = "off";
    const lngInput = document.createElement("input");
    lngInput.className = "input data";
    lngInput.inputMode = "decimal";
    lngInput.placeholder = "-122.4194";
    lngInput.autocomplete = "off";
    const useCoordinates = document.createElement("button");
    useCoordinates.type = "button";
    useCoordinates.className = "button";
    useCoordinates.textContent = "Use coordinates";
    const coordinateStatus = document.createElement("p");
    coordinateStatus.className = "field__hint";
    coordinateStatus.setAttribute("role", "status");
    const coordinateRow = document.createElement("div");
    coordinateRow.className = "advanced__coordinate-row";
    coordinateRow.append(labelled("Latitude", latInput), labelled("Longitude", lngInput), useCoordinates);
    coordinates.append(legend, coordinateRow, coordinateStatus);
    useCoordinates.addEventListener("click", () => {
        const latitude = parseCoordinate(latInput.value);
        const longitude = parseCoordinate(lngInput.value);
        if (latitude === null || latitude < -90 || latitude > 90) {
            coordinateStatus.className = "field__error";
            coordinateStatus.textContent = "Latitude must be a number between -90 and 90.";
            latInput.focus();
            return;
        }
        if (longitude === null || longitude < -180 || longitude > 180) {
            coordinateStatus.className = "field__error";
            coordinateStatus.textContent = "Longitude must be a number between -180 and 180.";
            lngInput.focus();
            return;
        }
        const label = `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`;
        destination = { lat: latitude, lng: longitude, label };
        destinationIsBroad = false;
        destinationBox.setText(label);
        destinationBox.setError(null);
        showDestinationNote();
        coordinateStatus.className = "field__hint";
        coordinateStatus.textContent = `Destination set to ${label}.`;
    });
    const advancedBody = document.createElement("div");
    advancedBody.className = "advanced__body";
    advancedBody.append(optionsRow, coordinates);
    advanced.append(advancedSummary, advancedBody);
    // Submit -----------------------------------------------------------------
    const submit = document.createElement("button");
    submit.type = "submit";
    submit.className = "button button--primary button--block";
    submit.textContent = "Find photography spots";
    const status = document.createElement("p");
    status.className = "status";
    status.setAttribute("role", "status");
    form.append(destinationBox.field, activityBox.field, advanced, submit, status);
    const example = document.createElement("p");
    example.className = "hero__example";
    const exampleText = document.createElement("span");
    exampleText.textContent = "Not sure yet? ";
    const exampleButton = document.createElement("button");
    exampleButton.type = "button";
    exampleButton.className = "text-button";
    exampleButton.textContent = "Open the Muscat example";
    exampleButton.addEventListener("click", handlers.onUseDemo);
    example.append(exampleText, exampleButton);
    root.append(header, form, example);
    function clearRecovery() {
        recovery?.remove();
        recovery = null;
    }
    function renderRecovery(error) {
        clearRecovery();
        const panel = document.createElement("section");
        panel.className = "recovery-panel";
        panel.setAttribute("role", "alert");
        const title = document.createElement("h2");
        title.textContent = "Scout could not complete the live search.";
        const message = document.createElement("p");
        message.textContent =
            error instanceof ApiRequestError ? error.message : "Map or weather data did not respond in time.";
        const hint = document.createElement("p");
        hint.className = "muted";
        hint.textContent =
            error instanceof ApiRequestError && error.recoveryHint !== null
                ? error.recoveryHint
                : "Retry once, or open the Muscat example to see the full flow.";
        const actions = document.createElement("div");
        actions.className = "recovery-panel__actions";
        const retry = document.createElement("button");
        retry.className = "button button--primary";
        retry.type = "button";
        retry.textContent = "Retry live scout";
        retry.addEventListener("click", () => form.requestSubmit());
        const demo = document.createElement("button");
        demo.className = "button";
        demo.type = "button";
        demo.textContent = "Open Muscat demo";
        demo.addEventListener("click", handlers.onUseDemo);
        actions.append(retry, demo);
        panel.append(title, message, hint, actions);
        recovery = panel;
        root.insertBefore(panel, example);
    }
    function renderSkeleton() {
        const skeleton = document.createElement("section");
        skeleton.className = "results-skeleton";
        skeleton.setAttribute("aria-hidden", "true");
        for (let index = 0; index < 3; index += 1) {
            const card = document.createElement("div");
            card.className = "skeleton-card";
            const media = document.createElement("div");
            media.className = "skeleton-block skeleton-block--media";
            const lines = document.createElement("div");
            lines.className = "skeleton-card__lines";
            for (const width of ["62%", "40%", "86%"]) {
                const line = document.createElement("div");
                line.className = "skeleton-block";
                line.style.width = width;
                lines.append(line);
            }
            card.append(lines, media);
            skeleton.append(card);
        }
        return skeleton;
    }
    function resolveActivity() {
        if (activity !== null)
            return activity;
        const typed = activityBox.input.value.trim();
        if (typed === "")
            return null;
        const match = matchActivities(typed)[0] ?? null;
        if (match !== null) {
            activity = match;
            activityBox.setText(match.label);
        }
        return match;
    }
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        if (submitting)
            return;
        destinationBox.close();
        activityBox.close();
        if (destination === null) {
            destinationBox.setError(destinationBox.input.value.trim() === ""
                ? "Choose where you are shooting."
                : "Pick a place from the suggestions, use your location, or enter coordinates under Advanced options.");
            destinationBox.input.focus();
            return;
        }
        const chosen = resolveActivity();
        if (chosen === null) {
            activityBox.setError("Choose what you are shooting.");
            activityBox.input.focus();
            return;
        }
        const radiusValue = Number(radius.value);
        if (!Number.isFinite(radiusValue) || radiusValue < bounds.min || radiusValue > bounds.max) {
            advanced.open = true;
            status.className = "status status--error";
            status.textContent = `Search radius must be between ${bounds.min} and ${bounds.max} ${unit}.`;
            radius.focus();
            return;
        }
        submitting = true;
        submit.disabled = true;
        submit.textContent = "Finding spots…";
        form.setAttribute("aria-busy", "true");
        clearRecovery();
        status.className = "status";
        status.textContent = `Checking places near ${shortPlaceName(destination.label)} against light windows and live weather…`;
        const skeleton = renderSkeleton();
        root.insertBefore(skeleton, example);
        const slowNotice = setTimeout(() => {
            status.textContent = "The free map service is slow right now. Still searching…";
        }, SLOW_SEARCH_MS);
        handlers
            .onSubmit({
            location: destination,
            activity: chosen,
            radiusMiles: radiusToMiles(radiusValue, settings.units),
            travelStyle: style.value,
        })
            .catch((error) => {
            submitting = false;
            submit.disabled = false;
            submit.textContent = "Find photography spots";
            form.setAttribute("aria-busy", "false");
            skeleton.remove();
            status.className = "status status--error";
            status.textContent = "Live scout stopped before recommendations were ready.";
            renderRecovery(error);
        })
            .finally(() => clearTimeout(slowNotice));
    });
}
