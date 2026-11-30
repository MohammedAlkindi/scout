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

export interface SettingsPanelOptions {
  panel: HTMLElement;
  overlay: HTMLElement;
  openButton: HTMLElement;
  settings: Settings;
  onChange: (settings: Settings) => void;
}

function applyTheme(theme: Settings["theme"]): void {
  if (theme === "system") {
    document.documentElement.removeAttribute("data-theme");
    return;
  }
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
  values: readonly T[],
  active: T,
  className: string,
  onSelect: (value: T) => void,
): HTMLElement {
  const row = document.createElement("div");
  row.className = className;
  for (const value of values) {
    const segment = button(value, "segment");
    segment.setAttribute("aria-pressed", String(value === active));
    segment.addEventListener("click", () => onSelect(value));
    row.appendChild(segment);
  }
  return row;
}

function section(title: string): HTMLElement {
  const wrapper = document.createElement("section");
  wrapper.className = "settings-section";
  const heading = document.createElement("h2");
  heading.className = "settings-section__title";
  heading.textContent = title;
  wrapper.appendChild(heading);
  return wrapper;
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

    const units = section("Units");
    units.appendChild(
      renderSegmented(
        ["metric", "imperial"],
        settings.units,
        "segmented",
        (unitsValue) => {
          update({ ...current, units: unitsValue });
        },
      ),
    );

    const radius = section("Default search radius");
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
      const radiusMiles = radiusToMiles(Number(range.value), current.units);
      update({ ...current, radiusMiles });
    });
    radiusRow.append(range, radiusValue);
    radius.appendChild(radiusRow);

    const activities = section("Preferred activity types");
    const chips = document.createElement("div");
    chips.className = "chip-grid";
    for (const activity of ACTIVITY_TYPES) {
      const chip = button(activity, "chip");
      chip.setAttribute(
        "aria-pressed",
        String(settings.activityTypes.includes(activity)),
      );
      chip.addEventListener("click", () => {
        const hasActivity = current.activityTypes.includes(activity);
        const activityTypes = hasActivity
          ? current.activityTypes.filter((candidate) => candidate !== activity)
          : [...current.activityTypes, activity];
        update({ ...current, activityTypes });
      });
      chips.appendChild(chip);
    }
    activities.appendChild(chips);

    const time = section("Time format");
    time.appendChild(
      renderSegmented(
        ["12h", "24h"],
        settings.timeFormat,
        "segmented",
        (timeFormat) => {
          update({ ...current, timeFormat });
        },
      ),
    );

    const theme = section("Theme");
    theme.appendChild(
      renderSegmented(
        ["system", "dark", "light"],
        settings.theme,
        "segmented segmented--three",
        (themeValue) => {
          update({ ...current, theme: themeValue });
        },
      ),
    );

    options.panel.append(header, units, radius, activities, time, theme);
  }

  function openPanel(): void {
    returnFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : options.openButton;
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
