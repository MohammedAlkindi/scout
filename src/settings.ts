import type { Settings } from "./types.js";
import {
  radiusBounds,
  radiusForDisplay,
  radiusToMiles,
  radiusUnitLabel,
} from "./units.js";

const ACTIVITY_TYPES = [
  "landscape",
  "portrait",
  "urban",
  "wildlife",
  "hiking",
  "astro",
] as const;

const REPOSITORY_URL = "https://github.com/MohammedAlkindi/scout";
const BUG_REPORT_URL = `${REPOSITORY_URL}/issues/new?template=bug_report.yml`;
const IDEA_URL = `${REPOSITORY_URL}/issues/new?template=feature_request.yml`;

export interface SettingsPanelOptions {
  panel: HTMLElement;
  overlay: HTMLElement;
  openButton: HTMLElement;
  settings: Settings;
  onChange: (settings: Settings) => void;
  /** Saved scouts on this device, excluding drafts and the example. */
  sessionCount: () => number;
  onClearSessions: () => void;
}

function applyTheme(theme: Settings["theme"]): void {
  // Light is the default look; dark applies only when chosen, or when
  // "system" is chosen and the operating system prefers dark.
  document.documentElement.dataset.theme = theme;
}

function setOpen(
  panel: HTMLElement,
  overlay: HTMLElement,
  isOpen: boolean,
): void {
  panel.classList.toggle("settings-panel--open", isOpen);
  if (panel instanceof HTMLDialogElement) {
    if (isOpen && !panel.open) panel.showModal();
    else if (!isOpen && panel.open) panel.close();
  }
  overlay.classList.toggle("settings-overlay--open", isOpen);
  panel.setAttribute("aria-hidden", String(!isOpen));
}

function button(label: string, className: string): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = label;
  return element;
}

function renderSegmented<T extends string>(
  values: ReadonlyArray<readonly [T, string]>,
  active: T,
  groupLabel: string,
  onSelect: (value: T) => void,
): HTMLElement {
  const row = document.createElement("div");
  row.className = "segmented";
  row.setAttribute("role", "group");
  row.setAttribute("aria-label", groupLabel);
  for (const [value, label] of values) {
    const segment = button(label, "segment");
    segment.setAttribute("aria-pressed", String(value === active));
    segment.addEventListener("click", () => onSelect(value));
    row.appendChild(segment);
  }
  return row;
}

function section(title: string, description?: string): HTMLElement {
  const wrapper = document.createElement("section");
  wrapper.className = "settings-section";
  const heading = document.createElement("h2");
  heading.className = "settings-section__title";
  heading.textContent = title;
  wrapper.appendChild(heading);
  if (description !== undefined) {
    const text = document.createElement("p");
    text.className = "settings-section__description";
    text.textContent = description;
    wrapper.appendChild(text);
  }
  return wrapper;
}

function setting(label: string, control: HTMLElement): HTMLElement {
  const row = document.createElement("div");
  row.className = "settings-row";
  const caption = document.createElement("span");
  caption.className = "settings-row__label";
  caption.textContent = label;
  row.append(caption, control);
  return row;
}

function externalLink(text: string, href: string): HTMLAnchorElement {
  const link = document.createElement("a");
  link.className = "text-link";
  link.href = href;
  link.target = "_blank";
  link.rel = "noreferrer";
  link.textContent = text;
  return link;
}

export function applySettings(settings: Settings): void {
  applyTheme(settings.theme);
}

export function initSettingsPanel(options: SettingsPanelOptions): {
  render: (settings: Settings) => void;
} {
  let current = options.settings;
  let returnFocus: HTMLElement | null = null;

  function update(next: Settings): void {
    current = next;
    applySettings(current);
    options.onChange(current);
    render(current);
  }

  function render(settings: Settings): void {
    // Re-rendering replaces the controls; put focus back on the same one.
    const active = document.activeElement;
    const focusedKey =
      active instanceof HTMLElement && options.panel.contains(active)
        ? `${active.closest("[aria-label]")?.getAttribute("aria-label") ?? ""}|${active.getAttribute("aria-label") ?? active.textContent ?? ""}`
        : null;
    options.panel.textContent = "";
    options.panel.setAttribute("role", "dialog");
    options.panel.setAttribute("aria-modal", "true");

    const header = document.createElement("div");
    header.className = "settings-panel__header";
    const title = document.createElement("h1");
    title.id = "settings-title";
    title.textContent = "Settings";
    options.panel.setAttribute("aria-labelledby", title.id);
    const close = button("×", "icon-button settings-panel__close");
    close.setAttribute("aria-label", "Close settings");
    close.addEventListener("click", () => closePanel());
    header.append(title, close);

    const body = document.createElement("div");
    body.className = "settings-panel__body";

    const appearance = section("Appearance");
    appearance.appendChild(
      setting(
        "Theme",
        renderSegmented(
          [
            ["light", "Light"],
            ["dark", "Dark"],
            ["system", "System"],
          ],
          settings.theme,
          "Theme",
          (theme) => update({ ...current, theme }),
        ),
      ),
    );

    const unitsAndTime = section(
      "Units and time",
      "Light windows are shown in the destination's time zone, with your device's time alongside when they differ.",
    );
    unitsAndTime.append(
      setting(
        "Distance",
        renderSegmented(
          [
            ["metric", "Metric"],
            ["imperial", "Imperial"],
          ],
          settings.units,
          "Distance units",
          (units) => update({ ...current, units }),
        ),
      ),
      setting(
        "Clock",
        renderSegmented(
          [
            ["12h", "12h"],
            ["24h", "24h"],
          ],
          settings.timeFormat,
          "Clock format",
          (timeFormat) => update({ ...current, timeFormat }),
        ),
      ),
    );

    const search = section(
      "Search preferences",
      "Defaults for new scouts. Each scout can change them under Advanced options.",
    );
    const radiusRow = document.createElement("div");
    radiusRow.className = "range-row";
    const range = document.createElement("input");
    range.type = "range";
    const unit = radiusUnitLabel(settings.units);
    const bounds = radiusBounds(settings.units);
    range.setAttribute(
      "aria-label",
      `Default search radius in ${unit === "km" ? "kilometres" : "miles"}`,
    );
    range.min = String(bounds.min);
    range.max = String(bounds.max);
    range.value = String(radiusForDisplay(settings.radiusMiles, settings.units));
    const radiusValue = document.createElement("span");
    radiusValue.className = "data";
    radiusValue.textContent = `${range.value} ${unit}`;
    range.addEventListener("input", () => {
      radiusValue.textContent = `${range.value} ${unit}`;
    });
    range.addEventListener("change", () => {
      update({ ...current, radiusMiles: radiusToMiles(Number(range.value), current.units) });
    });
    radiusRow.append(range, radiusValue);
    search.appendChild(setting("Search radius", radiusRow));

    const chips = document.createElement("div");
    chips.className = "chip-grid";
    chips.setAttribute("role", "group");
    chips.setAttribute("aria-label", "Activity types to list first");
    for (const activity of ACTIVITY_TYPES) {
      const chip = button(activity, "chip");
      chip.setAttribute("aria-pressed", String(settings.activityTypes.includes(activity)));
      chip.addEventListener("click", () => {
        const hasActivity = current.activityTypes.includes(activity);
        const activityTypes = hasActivity
          ? current.activityTypes.filter((candidate) => candidate !== activity)
          : [...current.activityTypes, activity];
        update({ ...current, activityTypes });
      });
      chips.appendChild(chip);
    }
    search.appendChild(setting("List these activity types first", chips));

    const data = section(
      "Saved data and privacy",
      "Scouts, notes and settings are stored only in this browser. Running a scout sends the search point, activity and radius to Scout's server. Share links include the results, never your notes.",
    );
    const count = options.sessionCount();
    const countText = document.createElement("p");
    countText.className = "settings-row__label";
    countText.textContent =
      count === 1 ? "1 saved scout on this device." : `${count} saved scouts on this device.`;
    const clear = button("Delete saved scouts", "button button--danger");
    clear.disabled = count === 0;
    clear.addEventListener("click", () => {
      if (!window.confirm("Delete every saved scout and its notes from this browser? This cannot be undone.")) return;
      options.onClearSessions();
      render(current);
    });
    const dataRow = document.createElement("div");
    dataRow.className = "settings-row";
    dataRow.append(countText, clear);
    data.appendChild(dataRow);

    const about = section(
      "About and feedback",
      "Scout is an open-source personal project. Recommendations come from OpenStreetMap, Open-Meteo and Scout's own scoring; verify access and conditions locally.",
    );
    const links = document.createElement("p");
    links.className = "settings-links";
    links.append(
      externalLink("Report a problem", BUG_REPORT_URL),
      externalLink("Suggest an improvement", IDEA_URL),
      externalLink("Source code (MIT)", REPOSITORY_URL),
    );
    const feedbackNote = document.createElement("p");
    feedbackNote.className = "settings-section__description";
    feedbackNote.textContent =
      "Feedback opens a GitHub issue. Please leave out exact home locations and anything personal.";
    about.append(links, feedbackNote);

    body.append(appearance, unitsAndTime, search, data, about);
    options.panel.append(header, body);

    if (focusedKey !== null) {
      const again = Array.from(options.panel.querySelectorAll<HTMLElement>("button, input")).find(
        (element) =>
          `${element.closest("[aria-label]")?.getAttribute("aria-label") ?? ""}|${element.getAttribute("aria-label") ?? element.textContent ?? ""}` ===
          focusedKey,
      );
      again?.focus();
    }
  }

  function openPanel(): void {
    returnFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : options.openButton;
    render(current);
    setOpen(options.panel, options.overlay, true);
    options.panel
      .querySelector<HTMLButtonElement>("[aria-label='Close settings']")
      ?.focus();
  }

  function closePanel(): void {
    setOpen(options.panel, options.overlay, false);
    returnFocus?.focus();
  }

  options.panel.addEventListener("keydown", (event) => {
    if (
      event.key !== "Tab" ||
      options.panel.getAttribute("aria-hidden") === "true"
    )
      return;
    const controls = Array.from(
      options.panel.querySelectorAll<HTMLElement>(
        "button, input, select, textarea, a[href], [tabindex]",
      ),
    ).filter(
      (control) => control.tabIndex >= 0 && !control.hasAttribute("disabled"),
    );
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });

  options.openButton.addEventListener("click", openPanel);
  options.overlay.addEventListener("click", closePanel);
  options.panel.addEventListener("cancel", (event) => {
    event.preventDefault();
    closePanel();
  });
  document.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      options.panel.getAttribute("aria-hidden") !== "true"
    ) {
      closePanel();
    }
  });

  applySettings(current);
  render(current);

  return { render };
}
