import { activityForIntent } from "./activities.js";
import { fetchRecommendation } from "./api.js";
import { shortPlaceName } from "./destinations.js";
import {
  clearShareParamFromUrl,
  readSharedRecommendationFromUrl,
} from "./share.js";
import { applySettings, initSettingsPanel } from "./settings.js";
import {
  createSession,
  createDemoSession,
  DEMO_SESSION_NAME,
  deleteSession,
  duplicateSession,
  loadSessions,
  loadSettings,
  saveSettings,
  saveSessions,
  upsertSession,
} from "./storage.js";
import type {
  FieldPlan,
  RecommendationItem,
  RecommendationRequest,
  RecommendationResponse,
  Session,
  SessionLocation,
} from "./types.js";
import { placeKey, readFieldPlan, renderFieldPlan } from "./views/fieldPlan.js";
import { buildStaleNotice, renderResults } from "./views/results.js";
import { renderSearch } from "./views/search.js";

const LOCATION_PENDING_LABEL = "Location pending";
/** Show the saved-scout filter only once the list is long enough to need it. */
const SESSION_SEARCH_THRESHOLD = 6;

/**
 * A scout moves through three views: the search form, the shortlist and the
 * plan for one place. The step bar is the only way between them, and it
 * appears once there is more than one step to go to.
 */
type Step = "search" | "shortlist" | "plan";

const STEPS: ReadonlyArray<{ id: Step; label: string }> = [
  { id: "search", label: "Search" },
  { id: "shortlist", label: "Shortlist" },
  { id: "plan", label: "Plan" },
];

function closeNavigation(): void {
  const dialog = document.getElementById(
    "mobile-nav",
  ) as HTMLDialogElement | null;
  if (dialog?.open) dialog.close();
}

interface AppElements {
  sidebar: HTMLElement;
  sidebarToggle: HTMLButtonElement;
  sessionList: HTMLElement;
  newSession: HTMLButtonElement;
  sessionSearch: HTMLInputElement;
  mainContent: HTMLElement;
  activeTitle: HTMLElement;
  steps: HTMLElement;
  settingsPanel: HTMLElement;
  settingsOverlay: HTMLElement;
  settingsOpen: HTMLButtonElement;
}

interface AppState {
  sessions: Session[];
  activeSessionId: string;
  settings: ReturnType<typeof loadSettings>;
  /** The step the user picked; null means the furthest step the session allows. */
  step: Step | null;
  sessionQuery: string;
  /** Move keyboard focus to the view heading on the next render. */
  focusHeading: boolean;
  planSaveFailed: boolean;
}

function requireElement<T extends HTMLElement>(
  id: string,
  constructor: { new (): T },
): T {
  const element = document.getElementById(id);
  if (!(element instanceof constructor)) {
    throw new Error(`Missing #${id}`);
  }
  return element;
}

function getElements(): AppElements {
  return {
    sidebar: requireElement("sidebar", HTMLElement),
    sidebarToggle: requireElement("sidebar-toggle", HTMLButtonElement),
    sessionList: requireElement("session-list", HTMLElement),
    newSession: requireElement("new-session", HTMLButtonElement),
    sessionSearch: requireElement("session-search", HTMLInputElement),
    mainContent: requireElement("main-content", HTMLElement),
    activeTitle: requireElement("active-session-title", HTMLElement),
    steps: requireElement("steps", HTMLElement),
    settingsPanel: requireElement("settings-panel", HTMLElement),
    settingsOverlay: requireElement("settings-overlay", HTMLElement),
    settingsOpen: requireElement("settings-open", HTMLButtonElement),
  };
}

function formatSessionTime(iso: string): string {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
  }).format(new Date(iso));
}

function activeSession(state: AppState): Session {
  const session = state.sessions.find(
    (candidate) => candidate.id === state.activeSessionId,
  );
  if (session !== undefined) {
    return session;
  }
  return state.sessions[0] ?? createSession();
}

function sessionHasLocation(session: Session): boolean {
  return session.location.label !== LOCATION_PENDING_LABEL;
}

function isUntouchedDraft(session: Session): boolean {
  return (
    !sessionHasLocation(session) &&
    session.intent.trim() === "" &&
    session.results === null
  );
}

function isDemoSession(session: Session): boolean {
  return (
    session.name === DEMO_SESSION_NAME &&
    session.location.label === "Muscat, Oman"
  );
}

function ensureDemoSession(sessions: Session[]): Session[] {
  if (sessions.some(isDemoSession)) {
    return sessions;
  }
  return [...sessions, createDemoSession()];
}

function updateSession(state: AppState, session: Session): void {
  state.sessions = upsertSession(session);
  state.activeSessionId = session.id;
}

function openDemoSession(state: AppState): void {
  const existingDemo = state.sessions.find(isDemoSession);
  if (existingDemo !== undefined) {
    state.activeSessionId = existingDemo.id;
    saveSessions(state.sessions);
    return;
  }

  const demo = createDemoSession();
  state.sessions = [...state.sessions, demo];
  state.activeSessionId = demo.id;
  saveSessions(state.sessions);
}

/** Distinct places from real saved scouts, newest first, for the search form. */
function recentLocations(state: AppState): SessionLocation[] {
  const seen = new Set<string>();
  const recent: SessionLocation[] = [];
  for (const session of state.sessions) {
    if (isDemoSession(session) || !sessionHasLocation(session)) continue;
    if (session.location.label === "Shared location") continue;
    const key = session.location.label.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    recent.push(session.location);
    if (recent.length === 4) break;
  }
  return recent;
}

function chosenPlace(session: Session): RecommendationItem | undefined {
  const key = session.fieldPlan?.placeKey;
  if (!key || session.results === null) return undefined;
  return session.results.recommendations.find(
    (item) => placeKey(item) === key,
  );
}

function stepAvailable(session: Session, step: Step): boolean {
  switch (step) {
    case "search":
      return true;
    case "shortlist":
      return session.results !== null;
    case "plan":
      return chosenPlace(session) !== undefined;
  }
}

function furthestStep(session: Session): Step {
  if (chosenPlace(session) !== undefined) return "plan";
  if (session.results !== null) return "shortlist";
  return "search";
}

function currentStep(state: AppState, session: Session): Step {
  if (state.step !== null && stepAvailable(session, state.step)) {
    return state.step;
  }
  return furthestStep(session);
}

function goTo(state: AppState, step: Step | null): void {
  state.step = step;
  state.focusHeading = true;
}

function renderSteps(
  elements: AppElements,
  state: AppState,
  session: Session,
  renderApp: () => void,
): void {
  const current = currentStep(state, session);
  elements.steps.textContent = "";
  elements.steps.hidden = session.results === null;
  for (const step of STEPS) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "steps__item";
    button.textContent = step.label;
    button.disabled = !stepAvailable(session, step.id);
    if (step.id === current) {
      button.setAttribute("aria-current", "step");
    }
    button.addEventListener("click", () => {
      if (currentStep(state, activeSession(state)) === step.id) return;
      goTo(state, step.id);
      renderApp();
    });
    elements.steps.appendChild(button);
  }
}

function createMenuButton(
  label: string,
  onClick: () => void,
): HTMLButtonElement {
  const item = document.createElement("button");
  item.type = "button";
  item.textContent = label;
  item.addEventListener("click", (event) => {
    event.stopPropagation();
    onClick();
  });
  return item;
}

function dotsIcon(): SVGSVGElement {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  svg.setAttribute("aria-hidden", "true");
  for (const cx of [3, 8, 13]) {
    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("cx", String(cx));
    dot.setAttribute("cy", "8");
    dot.setAttribute("r", "1.5");
    dot.setAttribute("fill", "currentColor");
    svg.appendChild(dot);
  }
  return svg;
}

function closeSessionMenus(except?: HTMLElement): void {
  for (const popover of Array.from(
    document.querySelectorAll<HTMLElement>(".session-menu .menu-popover"),
  )) {
    if (popover !== except) popover.hidden = true;
  }
  for (const trigger of Array.from(
    document.querySelectorAll<HTMLElement>(".session-menu__trigger"),
  )) {
    if (trigger.nextElementSibling !== except) {
      trigger.setAttribute("aria-expanded", "false");
    }
  }
}

function sessionRow(
  session: Session,
  state: AppState,
  renderApp: () => void,
): HTMLElement {
  const row = document.createElement("div");
  const isActive = session.id === state.activeSessionId;
  row.className = `session-button${isActive ? " session-button--active" : ""}`;
  const selector = document.createElement("button");
  selector.className = "session-button__select";
  selector.type = "button";
  selector.addEventListener("click", () => {
    state.activeSessionId = session.id;
    goTo(state, null);
    closeNavigation();
    renderApp();
  });
  if (isActive) {
    selector.setAttribute("aria-current", "true");
  }

  const title = document.createElement("span");
  title.className = "session-button__title";
  title.textContent = session.name;
  const meta = document.createElement("span");
  meta.className = "session-button__meta";
  meta.textContent = isDemoSession(session)
    ? "Example · bundled data"
    : `${shortPlaceName(session.location.label)} · ${formatSessionTime(session.createdAt)}`;
  selector.append(title, meta);

  const menu = document.createElement("span");
  menu.className = "session-menu";
  const trigger = document.createElement("button");
  trigger.className = "icon-button session-menu__trigger";
  trigger.type = "button";
  trigger.appendChild(dotsIcon());
  trigger.setAttribute("aria-label", `Session actions for ${session.name}`);
  trigger.setAttribute("aria-haspopup", "menu");
  trigger.setAttribute("aria-expanded", "false");
  const popover = document.createElement("span");
  popover.className = "menu-popover";
  popover.setAttribute("role", "menu");
  popover.hidden = true;

  trigger.addEventListener("click", (event) => {
    event.stopPropagation();
    const open = popover.hidden;
    closeSessionMenus(popover);
    popover.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
  });

  popover.append(
    createMenuButton("Rename", () => {
      const nextName = window.prompt("Rename this scout", session.name);
      if (nextName !== null && nextName.trim()) {
        updateSession(state, { ...session, name: nextName.trim() });
        renderApp();
      }
    }),
    createMenuButton("Duplicate", () => {
      const duplicate = duplicateSession(session);
      state.sessions = [duplicate, ...state.sessions];
      saveSessions(state.sessions);
      state.activeSessionId = duplicate.id;
      goTo(state, null);
      renderApp();
    }),
    createMenuButton("Delete", () => {
      if (!window.confirm(`Delete “${session.name}” from this device?`))
        return;
      state.sessions = deleteSession(session.id);
      if (state.sessions.length === 0) {
        const fresh = createSession();
        state.sessions = [fresh];
        saveSessions(state.sessions);
      }
      state.activeSessionId = state.sessions[0]?.id ?? createSession().id;
      goTo(state, null);
      renderApp();
    }),
  );
  for (const item of Array.from(popover.children)) {
    item.setAttribute("role", "menuitem");
  }

  menu.append(trigger, popover);
  row.append(selector, menu);
  return row;
}

function groupHeading(text: string): HTMLElement {
  const heading = document.createElement("h2");
  heading.className = "sidebar__group";
  heading.textContent = text;
  return heading;
}

function renderSidebar(
  elements: AppElements,
  state: AppState,
  renderApp: () => void,
): void {
  elements.sessionList.textContent = "";
  const saved = state.sessions.filter(
    (session) => !isUntouchedDraft(session) && !isDemoSession(session),
  );
  const examples = state.sessions.filter(isDemoSession);

  const showSearch = saved.length >= SESSION_SEARCH_THRESHOLD;
  elements.sessionSearch.hidden = !showSearch;
  if (!showSearch && state.sessionQuery !== "") {
    state.sessionQuery = "";
    elements.sessionSearch.value = "";
  }
  const query = state.sessionQuery.trim().toLowerCase();
  const matches = query
    ? saved.filter((session) =>
        [session.name, session.location.label, session.intent]
          .join(" ")
          .toLowerCase()
          .includes(query),
      )
    : saved;

  elements.sessionList.appendChild(groupHeading("Your scouts"));
  for (const session of matches) {
    elements.sessionList.appendChild(sessionRow(session, state, renderApp));
  }
  if (matches.length === 0) {
    const empty = document.createElement("p");
    empty.className = "session-empty";
    empty.textContent = query
      ? "No scouts match this search."
      : "Scouts you run are saved here, on this device.";
    elements.sessionList.appendChild(empty);
  }

  if (examples.length > 0 && !query) {
    elements.sessionList.appendChild(groupHeading("Example"));
    for (const session of examples) {
      elements.sessionList.appendChild(sessionRow(session, state, renderApp));
    }
  }
}

function planPlace(
  state: AppState,
  item: RecommendationItem,
  renderApp: () => void,
): void {
  const session = activeSession(state);
  const previous = readFieldPlan(session.fieldPlan);
  const key = placeKey(item);
  const plan: FieldPlan = {
    placeKey: key,
    notes: previous.notes,
    checks: previous.placeKey === key ? previous.checks : [],
  };
  state.planSaveFailed = false;
  try {
    updateSession(state, { ...session, fieldPlan: plan });
  } catch {
    // Storage is full or blocked: keep the plan in memory so the view still works.
    state.planSaveFailed = true;
    state.sessions = state.sessions.map((candidate) =>
      candidate.id === session.id ? { ...candidate, fieldPlan: plan } : candidate,
    );
  }
  goTo(state, "plan");
  renderApp();
}

function renderPlanView(
  wrapper: HTMLElement,
  state: AppState,
  session: Session,
  item: RecommendationItem,
  response: RecommendationResponse,
  onRefresh: () => void,
  onBack: () => void,
): void {
  const stale = buildStaleNotice(response, onRefresh);
  const section = document.createElement("section");
  renderFieldPlan(
    section,
    item,
    response,
    state.settings,
    readFieldPlan(session.fieldPlan),
    (next) => {
      const current = activeSession(state);
      updateSession(state, { ...current, fieldPlan: next });
    },
    onBack,
  );
  if (stale !== null) wrapper.appendChild(stale);
  wrapper.appendChild(section);
  if (state.planSaveFailed) {
    const status = section.querySelector("[role=status]");
    if (status !== null) {
      status.textContent =
        "Couldn’t save locally. Download your brief to keep a copy.";
    }
  }
}

function sessionTitle(session: Session): string {
  return isUntouchedDraft(session) ? "New scout" : session.name;
}

function renderActiveSession(
  elements: AppElements,
  state: AppState,
  renderApp: () => void,
): void {
  const session = activeSession(state);
  const step = currentStep(state, session);
  elements.activeTitle.textContent = sessionTitle(session);
  renderSteps(elements, state, session, renderApp);
  elements.mainContent.textContent = "";

  const wrapper = document.createElement("div");
  wrapper.className = `view view--${step}`;
  elements.mainContent.appendChild(wrapper);

  const onRefresh = (): void => {
    goTo(state, "search");
    renderApp();
    elements.mainContent
      .querySelector<HTMLFormElement>(".scout-form")
      ?.requestSubmit();
  };

  if (step === "search" || session.results === null) {
    renderSearch(wrapper, session, state.settings, recentLocations(state), {
      onSubmit: async ({ location, activity, radiusMiles, travelStyle }) => {
        const request: RecommendationRequest = {
          latitude: location.lat,
          longitude: location.lng,
          intent: activity.intent,
          radius_miles: radiusMiles,
          travel_style: travelStyle,
          shot_type: activity.shotType,
        };
        const response = await fetchRecommendation(request);
        const current =
          state.sessions.find((candidate) => candidate.id === session.id) ??
          session;
        const nextSession: Session = {
          ...current,
          location,
          intent: activity.intent,
          results: response,
          searchRadiusMiles: radiusMiles,
          travelStyle,
          fieldPlan: current.fieldPlan
            ? { ...current.fieldPlan, placeKey: "", checks: [] }
            : undefined,
          name: `${activity.label} · ${shortPlaceName(location.label)}`,
        };
        state.sessions = upsertSession(nextSession);
        if (state.activeSessionId !== session.id) return;
        goTo(state, "shortlist");
        renderApp();
      },
      onUseDemo: () => {
        openDemoSession(state);
        goTo(state, null);
        renderApp();
      },
    });
  } else if (step === "shortlist") {
    renderResults(
      wrapper,
      session.results,
      state.settings,
      session.fieldPlan?.placeKey ?? "",
      {
        onPlan: (item) => planPlace(state, item, renderApp),
        onRefresh,
        onEditSearch: () => {
          goTo(state, "search");
          renderApp();
        },
      },
      {
        destination: session.location.label,
        activity: activityForIntent(session.intent)?.label ?? null,
      },
    );
  } else {
    const item = chosenPlace(session);
    if (item === undefined) {
      goTo(state, "shortlist");
      renderApp();
      return;
    }
    renderPlanView(wrapper, state, session, item, session.results, onRefresh, () => {
      goTo(state, "shortlist");
      renderApp();
    });
  }

  if (state.focusHeading) {
    state.focusHeading = false;
    elements.mainContent.scrollTop = 0;
    window.scrollTo({ top: 0 });
    wrapper.querySelector<HTMLElement>("h1")?.focus({ preventScroll: true });
  }
}

const ACTIVE_SESSION_KEY = "scout:active-session";

function readActiveSessionId(): string | null {
  try {
    return sessionStorage.getItem(ACTIVE_SESSION_KEY);
  } catch {
    return null;
  }
}

function rememberActiveSessionId(id: string): void {
  try {
    sessionStorage.setItem(ACTIVE_SESSION_KEY, id);
  } catch {
    // Storage blocked: a reload opens the search form instead.
  }
}

function sharedSessionFromResponse(response: RecommendationResponse): Session {
  const name = response.intent.trim()
    ? `Shared: ${activityForIntent(response.intent)?.label ?? response.intent.trim().slice(0, 36)}`
    : "Shared scout";
  return {
    id: crypto.randomUUID(),
    createdAt: response.generated_at,
    location: {
      lat: response.latitude,
      lng: response.longitude,
      label: "Shared location",
    },
    intent: response.intent,
    results: response,
    name,
  };
}

function main(): void {
  const elements = getElements();
  const sharedResponse = readSharedRecommendationFromUrl();
  const sessions = loadSessions();
  // A new visit opens on the search form; a reload in the same tab returns
  // to the scout that was open. Saved scouts stay one click away either way.
  const resumed = readActiveSessionId();
  const firstSession =
    sessions.find((session) => session.id === resumed) ??
    sessions.find(isUntouchedDraft) ??
    createSession();
  const withFirst = sessions.includes(firstSession) ? sessions : [firstSession, ...sessions];
  const sessionsWithShare =
    sharedResponse === null
      ? withFirst
      : [sharedSessionFromResponse(sharedResponse), ...withFirst];
  const initialSessions = ensureDemoSession(sessionsWithShare);
  if (
    sharedResponse !== null ||
    initialSessions.length !== sessions.length
  ) {
    saveSessions(initialSessions);
  }
  if (sharedResponse !== null) {
    clearShareParamFromUrl();
  }

  const state: AppState = {
    sessions: initialSessions,
    activeSessionId:
      sharedResponse === null
        ? firstSession.id
        : (initialSessions[0]?.id ?? firstSession.id),
    settings: loadSettings(),
    step: null,
    sessionQuery: "",
    focusHeading: false,
    planSaveFailed: false,
  };

  const renderApp = (): void => {
    renderSidebar(elements, state, renderApp);
    renderActiveSession(elements, state, renderApp);
    rememberActiveSessionId(state.activeSessionId);
  };

  elements.newSession.addEventListener("click", () => {
    const existingDraft = state.sessions.find(isUntouchedDraft);
    if (existingDraft !== undefined) {
      state.activeSessionId = existingDraft.id;
    } else {
      const session = createSession();
      state.sessions = [session, ...state.sessions];
      state.activeSessionId = session.id;
      saveSessions(state.sessions);
    }
    goTo(state, null);
    closeNavigation();
    renderApp();
    elements.mainContent.querySelector<HTMLInputElement>("#destination")?.focus();
  });

  const mobileNav = requireElement("mobile-nav", HTMLDialogElement);
  const navMedia = window.matchMedia("(max-width: 760px)");
  const mountNavigation = (): void => {
    if (navMedia.matches) mobileNav.append(elements.sidebar);
    else {
      closeNavigation();
      document.querySelector(".app-shell")?.prepend(elements.sidebar);
    }
  };
  navMedia.addEventListener("change", mountNavigation);
  mountNavigation();
  elements.sidebarToggle.addEventListener("click", () => {
    mobileNav.showModal();
    elements.sidebarToggle.setAttribute("aria-expanded", "true");
  });
  mobileNav.addEventListener("close", () =>
    elements.sidebarToggle.setAttribute("aria-expanded", "false"),
  );
  mobileNav.addEventListener("click", (event) => {
    if (event.target === mobileNav) closeNavigation();
  });
  requireElement("nav-close", HTMLButtonElement).addEventListener(
    "click",
    closeNavigation,
  );

  document.addEventListener("click", () => closeSessionMenus());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSessionMenus();
  });

  elements.sessionSearch.addEventListener("input", () => {
    state.sessionQuery = elements.sessionSearch.value;
    renderSidebar(elements, state, renderApp);
  });

  elements.settingsOpen.addEventListener("click", closeNavigation);

  initSettingsPanel({
    panel: elements.settingsPanel,
    overlay: elements.settingsOverlay,
    openButton: elements.settingsOpen,
    settings: state.settings,
    sessionCount: () =>
      state.sessions.filter((session) => !isUntouchedDraft(session) && !isDemoSession(session)).length,
    onClearSessions: () => {
      const fresh = createSession();
      state.sessions = ensureDemoSession([fresh]);
      saveSessions(state.sessions);
      state.activeSessionId = fresh.id;
      goTo(state, null);
      renderApp();
    },
    onChange: (settings) => {
      state.settings = settings;
      saveSettings(settings);
      applySettings(settings);
      renderApp();
    },
  });

  renderApp();

  if ("serviceWorker" in navigator && window.location.protocol.startsWith("http")) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }
}

main();
