import { buildShareUrl } from "../share.js";
import { zoneNote } from "../time.js";
import type { RecommendationItem, RecommendationResponse, Settings } from "../types.js";
import { formatDistance } from "../units.js";
import {
  buildBreakdown,
  buildCaveats,
  buildOverflowMenu,
  buildPhoto,
  buildReportText,
  buildSources,
  confidenceLabel,
  copyText,
  directionsUrl,
  downloadText,
  lightLine,
  reasonText,
  reportFilename,
  safeStringList,
  SCORE_NOTE,
  sentence,
} from "./place.js";

export interface ShortlistHandlers {
  onPlan: (item: RecommendationItem) => void;
  onRefresh: () => void;
  onEditSearch: () => void;
}

export interface ShortlistContext {
  /** The saved destination label, e.g. "Jakarta, Java, Indonesia". */
  destination: string;
  /** The activity's display name, when it is one of Scout's activities. */
  activity: string | null;
}

export const FEEDBACK_URL = "https://github.com/MohammedAlkindi/scout/issues/new/choose";

function isStale(response: RecommendationResponse): boolean {
  return (
    Date.now() - new Date(response.generated_at).getTime() > 30 * 60_000 ||
    response.recommendations.every(
      (item) => new Date(item.best_window.end_utc).getTime() < Date.now(),
    )
  );
}

/** Shown on the shortlist and the plan when the result is old or its windows passed. */
export function buildStaleNotice(
  response: RecommendationResponse,
  onRefresh: () => void,
): HTMLElement | null {
  if (!isStale(response)) return null;
  const notice = document.createElement("section");
  notice.className = "notice";
  notice.setAttribute("role", "status");
  const text = document.createElement("p");
  text.textContent =
    "This is a saved result. Weather or light windows may be out of date; refresh before planning your trip.";
  const refresh = document.createElement("button");
  refresh.type = "button";
  refresh.className = "button";
  refresh.textContent = "Refresh live recommendations";
  refresh.addEventListener("click", onRefresh);
  notice.append(text, refresh);
  return notice;
}

interface MapBounds {
  west: number;
  east: number;
  south: number;
  north: number;
}

function buildBounds(response: RecommendationResponse): MapBounds {
  const latitudes = [response.latitude, ...response.recommendations.map((item) => item.latitude)];
  const longitudes = [response.longitude, ...response.recommendations.map((item) => item.longitude)];
  const minLat = Math.min(...latitudes);
  const maxLat = Math.max(...latitudes);
  const minLng = Math.min(...longitudes);
  const maxLng = Math.max(...longitudes);
  const latPadding = Math.max(0.012, (maxLat - minLat) * 0.28);
  const lngPadding = Math.max(0.012, (maxLng - minLng) * 0.28);
  return {
    west: minLng - lngPadding,
    east: maxLng + lngPadding,
    south: minLat - latPadding,
    north: maxLat + latPadding,
  };
}

function clampPercent(value: number): number {
  return Math.max(4, Math.min(96, value));
}

function mapPointStyle(item: RecommendationItem, bounds: MapBounds): { left: string; top: string } {
  const lngSpan = bounds.east - bounds.west || 1;
  const latSpan = bounds.north - bounds.south || 1;
  return {
    left: `${clampPercent(((item.longitude - bounds.west) / lngSpan) * 100)}%`,
    top: `${clampPercent(((bounds.north - item.latitude) / latSpan) * 100)}%`,
  };
}

function placeElement(rank: number): HTMLElement | null {
  return document.getElementById(`recommendation-${rank}`);
}

function pinElement(rank: number): HTMLElement | null {
  return document.querySelector<HTMLElement>(`.overview-map__pin[href="#recommendation-${rank}"]`);
}

function highlightPlace(rank: number, on: boolean): void {
  placeElement(rank)?.classList.toggle("place--active", on);
}

function highlightPin(rank: number, on: boolean): void {
  pinElement(rank)?.classList.toggle("overview-map__pin--active", on);
}

function revealPlace(rank: number): void {
  const card = placeElement(rank);
  if (card === null) return;
  card.scrollIntoView({ behavior: "smooth", block: "center" });
  card.classList.add("place--active");
  window.setTimeout(() => card.classList.remove("place--active"), 1200);
}

function buildMap(response: RecommendationResponse): HTMLElement {
  const aside = document.createElement("details");
  aside.className = "results-map";
  aside.open = window.matchMedia("(min-width: 1000px)").matches;
  const summary = document.createElement("summary");
  summary.textContent = "Map of these places";

  // Pins sit over an embedded map of the same bounding box. The embed is
  // not focusable and ignores pointer input (see styles.css), so panning or
  // zooming cannot move the map out from under the pins.
  const bounds = buildBounds(response);
  const map = document.createElement("div");
  map.className = "overview-map";
  const frame = document.createElement("iframe");
  frame.title = "Map of the shortlisted places";
  frame.loading = "lazy";
  frame.tabIndex = -1;
  frame.setAttribute("aria-hidden", "true");
  frame.referrerPolicy = "no-referrer-when-downgrade";
  const bbox = `${bounds.west},${bounds.south},${bounds.east},${bounds.north}`;
  frame.src = `https://www.openstreetmap.org/export/embed.html?bbox=${encodeURIComponent(bbox)}&layer=mapnik`;
  map.appendChild(frame);

  for (const item of response.recommendations) {
    const pin = document.createElement("a");
    pin.className = "overview-map__pin";
    pin.href = `#recommendation-${item.rank}`;
    pin.textContent = String(item.rank);
    pin.setAttribute("aria-label", `${item.location_name}, rank ${item.rank}`);
    const position = mapPointStyle(item, bounds);
    pin.style.left = position.left;
    pin.style.top = position.top;
    pin.addEventListener("mouseenter", () => highlightPlace(item.rank, true));
    pin.addEventListener("mouseleave", () => highlightPlace(item.rank, false));
    pin.addEventListener("focus", () => highlightPlace(item.rank, true));
    pin.addEventListener("blur", () => highlightPlace(item.rank, false));
    pin.addEventListener("click", (event) => {
      event.preventDefault();
      revealPlace(item.rank);
    });
    map.appendChild(pin);
  }

  const openMap = document.createElement("a");
  openMap.className = "text-link small";
  openMap.href = `https://www.openstreetmap.org/?mlat=${response.latitude}&mlon=${response.longitude}#map=13/${response.latitude}/${response.longitude}`;
  openMap.target = "_blank";
  openMap.rel = "noreferrer";
  openMap.textContent = "Open in OpenStreetMap";

  const note = document.createElement("p");
  note.className = "muted small";
  note.textContent =
    "Distances are straight-line from your search point. Crowd and access are estimates from public map tags, not live measurements.";

  aside.append(summary, map, openMap, note);
  return aside;
}

function buildSourceNotice(response: RecommendationResponse): HTMLElement | null {
  if (typeof response.source_note !== "string" || !response.source_note.trim()) return null;
  if (response.demo_mode !== true) {
    // Live sources are routine: a quiet line, not a box that pushes the places down.
    const line = document.createElement("p");
    line.className = "muted small source-line";
    line.textContent = response.source_note;
    return line;
  }
  const notice = document.createElement("section");
  notice.className = "source-notice";
  notice.setAttribute("role", "status");
  const label = document.createElement("strong");
  label.className = "source-notice__label";
  label.textContent = response.demo_mode === true ? "Demo fallback" : "Source status";
  const body = document.createElement("p");
  body.textContent = response.source_note;
  notice.append(label, body);
  return notice;
}

function buildShareControls(response: RecommendationResponse): HTMLElement {
  const controls = document.createElement("div");
  controls.className = "results-heading__share";
  const status = document.createElement("span");
  status.className = "status small";
  status.setAttribute("role", "status");
  const shareUrl = buildShareUrl(response);
  const copy = document.createElement("button");
  copy.className = "button button--quiet";
  copy.type = "button";
  copy.textContent = "Copy share link";
  copy.addEventListener("click", () => {
    void copyText(shareUrl)
      .then((copied) => {
        status.textContent = copied ? "Link copied" : "Copy unavailable. Open the link instead.";
      })
      .catch(() => {
        status.textContent = "Copy unavailable. Open the link instead.";
      });
  });
  const open = document.createElement("a");
  open.className = "text-link small";
  open.href = shareUrl;
  open.textContent = "Open share link";
  controls.append(copy, open, status);
  return controls;
}

function buildPlace(
  item: RecommendationItem,
  index: number,
  response: RecommendationResponse,
  settings: Settings,
  chosenKey: string,
  handlers: ShortlistHandlers,
): HTMLElement {
  const row = document.createElement("li");
  const card = document.createElement("article");
  const chosen = chosenKey === `${item.latitude},${item.longitude}`;
  card.className = `place${index === 0 ? " place--top" : ""}${chosen ? " place--chosen" : ""}`;
  card.id = `recommendation-${item.rank}`;
  card.setAttribute("aria-labelledby", `recommendation-${item.rank}-name`);

  const body = document.createElement("div");
  body.className = "place__body";

  const head = document.createElement("div");
  head.className = "place__head";
  const title = document.createElement("div");
  title.className = "place__title";
  const rank = document.createElement("span");
  rank.className = "place__rank";
  rank.textContent = String(item.rank);
  rank.setAttribute("aria-label", `Rank ${item.rank}`);
  const name = document.createElement("h2");
  name.className = "place__name";
  name.id = `recommendation-${item.rank}-name`;
  name.textContent = item.location_name;
  title.append(rank, name);
  const score = document.createElement("p");
  score.className = "place__score";
  score.setAttribute("aria-label", `Scout match ${item.score} out of 100`);
  const scoreValue = document.createElement("strong");
  scoreValue.textContent = String(item.score);
  const scoreLabel = document.createElement("span");
  scoreLabel.textContent = "Scout match";
  score.append(scoreValue, scoreLabel);
  head.append(title, score);

  const meta = document.createElement("p");
  meta.className = "place__meta";
  for (const text of [
    item.terrain_type,
    formatDistance(item.distance_miles, settings.units),
    `${confidenceLabel(item)} confidence`,
  ]) {
    const part = document.createElement("span");
    part.textContent = text;
    meta.appendChild(part);
  }

  const why = document.createElement("p");
  why.className = "place__why";
  why.textContent = reasonText(item);

  const conditions = document.createElement("p");
  conditions.className = "place__summary";
  conditions.textContent = sentence(item.conditions_summary);

  body.append(head, meta, lightLine(item, response, settings), why, conditions);

  const tags = safeStringList(item.reason_tags as unknown).slice(0, 4);
  if (tags.length > 0) {
    const list = document.createElement("ul");
    list.className = "place__reasons";
    list.setAttribute("aria-label", "Why it ranks here");
    for (const tag of tags) {
      const chip = document.createElement("li");
      chip.textContent = tag;
      list.appendChild(chip);
    }
    body.appendChild(list);
  }

  if (item.permit_required) {
    const permit = document.createElement("p");
    permit.className = "place__flag";
    permit.textContent = item.permit_notes ?? "A permit or fee may be required.";
    body.appendChild(permit);
  }

  const actions = document.createElement("div");
  actions.className = "place__actions";
  const choose = document.createElement("button");
  choose.type = "button";
  choose.className = `button${index === 0 ? " button--primary" : ""}`;
  choose.textContent = chosen ? "Open plan" : "Plan this place";
  choose.setAttribute("aria-label", `Plan ${item.location_name}`);
  choose.addEventListener("click", () => handlers.onPlan(item));
  const directions = document.createElement("a");
  directions.className = "button button--quiet";
  directions.href = directionsUrl(item);
  directions.target = "_blank";
  directions.rel = "noreferrer";
  directions.textContent = "Directions";
  directions.setAttribute("aria-label", `Directions to ${item.location_name}`);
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
  actions.append(choose, directions, more, actionStatus);
  body.appendChild(actions);

  const evidence = document.createElement("details");
  evidence.className = "place__details";
  const evidenceTitle = document.createElement("summary");
  evidenceTitle.textContent = "Why this score";
  const note = document.createElement("p");
  note.className = "muted small";
  note.textContent = SCORE_NOTE;
  const advice = document.createElement("p");
  advice.textContent = item.advice;
  evidence.append(evidenceTitle, buildBreakdown(item), advice, note, buildSources(item, response));

  const verify = document.createElement("details");
  verify.className = "place__details";
  const verifyTitle = document.createElement("summary");
  const caveatCount = safeStringList(item.caveats as unknown).length + (item.permit_required ? 1 : 0);
  verifyTitle.textContent = caveatCount > 0 ? `What to verify (${caveatCount})` : "What to verify";
  verify.append(verifyTitle, buildCaveats(item));
  body.append(evidence, verify);

  card.addEventListener("mouseenter", () => highlightPin(item.rank, true));
  card.addEventListener("mouseleave", () => highlightPin(item.rank, false));
  card.addEventListener("focusin", () => highlightPin(item.rank, true));
  card.addEventListener("focusout", () => highlightPin(item.rank, false));

  card.append(body, buildPhoto(item, 480, "place__photo"));
  row.appendChild(card);
  return row;
}

function feedbackRow(): HTMLElement {
  const row = document.createElement("p");
  row.className = "feedback-row muted small";
  const link = document.createElement("a");
  link.className = "text-link";
  link.href = FEEDBACK_URL;
  link.target = "_blank";
  link.rel = "noreferrer";
  link.textContent = "Report a problem or suggest an improvement";
  row.append("Did this shortlist miss? ", link, " (opens GitHub).");
  return row;
}

export function renderResults(
  root: HTMLElement,
  response: RecommendationResponse,
  settings: Settings,
  chosenKey: string,
  handlers: ShortlistHandlers,
  context: ShortlistContext,
): void {
  const place = context.destination === "Location pending" ? "your search point" : context.destination;
  if (response.recommendations.length === 0) {
    const empty = document.createElement("section");
    empty.className = "empty-state";
    const title = document.createElement("h1");
    title.textContent = "No recommendations found";
    title.tabIndex = -1;
    const body = document.createElement("p");
    body.className = "lede";
    body.textContent = `Try a wider radius or a different activity near ${place}.`;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "button button--primary";
    edit.textContent = "Edit search";
    edit.addEventListener("click", handlers.onEditSearch);
    empty.append(title, body, edit);
    root.appendChild(empty);
    return;
  }

  const header = document.createElement("header");
  header.className = "view-header results-heading";
  const text = document.createElement("div");
  text.className = "results-heading__text";
  const heading = document.createElement("h1");
  heading.textContent = "Compare your shortlist";
  heading.tabIndex = -1;
  const summary = document.createElement("p");
  summary.className = "lede";
  const activity = context.activity ?? `“${response.intent}”`;
  summary.textContent = `${response.recommendations.length} places for ${activity} near ${place}.`;
  const freshness = document.createElement("p");
  freshness.className = "muted small";
  const generated = new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(response.generated_at));
  freshness.textContent = `Generated ${generated}. ${zoneNote(response.timezone)}`;
  text.append(heading, summary, freshness);
  const sourceNotice = buildSourceNotice(response);
  if (sourceNotice !== null && response.demo_mode !== true) text.append(sourceNotice);

  const tools = document.createElement("div");
  tools.className = "results-heading__tools";
  const edit = document.createElement("button");
  edit.type = "button";
  edit.className = "button";
  edit.textContent = "Edit search";
  edit.addEventListener("click", handlers.onEditSearch);
  tools.append(edit, buildShareControls(response));
  header.append(text, tools);
  root.append(header);

  const stale = buildStaleNotice(response, handlers.onRefresh);
  if (stale !== null) root.append(stale);
  if (sourceNotice !== null && response.demo_mode === true) root.append(sourceNotice);

  const layout = document.createElement("div");
  layout.className = "shortlist";
  const list = document.createElement("ol");
  list.className = "shortlist__list";
  list.setAttribute("aria-label", "Scout recommendations");
  for (const [index, item] of response.recommendations.entries()) {
    list.appendChild(buildPlace(item, index, response, settings, chosenKey, handlers));
  }
  layout.append(buildMap(response), list);
  root.append(layout);

  if (response.travel_plan) {
    const priorities = document.createElement("details");
    priorities.className = "priority-note";
    const label = document.createElement("summary");
    label.textContent = "How your priorities affect the ranking";
    const explanation = document.createElement("p");
    explanation.textContent = response.travel_plan.explanation;
    priorities.append(label, explanation);
    root.append(priorities);
  }
  root.append(feedbackRow());
}
