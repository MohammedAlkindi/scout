import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";

const recommendationFixture = {
  latitude: 23.5791,
  longitude: 58.4026,
  intent: "quiet portrait location with soft light shade and easy access",
  shot_type: "portrait",
  generated_at: new Date().toISOString(),
  timezone: "Asia/Muscat",
  recommendations: [
    {
      rank: 1,
      location_name: "Azaiba Beach Park",
      latitude: 23.6019,
      longitude: 58.3912,
      distance_miles: 3.7,
      terrain_type: "urban park",
      best_window: {
        start_utc: new Date(Date.now() + 3600_000).toISOString(),
        end_utc: new Date(Date.now() + 5400_000).toISOString(),
      },
      light_phase: "golden_hour",
      score: 96,
      score_breakdown: { light: 100, weather: 92, crowd: 100, access: 88 },
      confidence: "medium",
      reason_tags: ["Golden-hour timing", "Low wind", "Close to origin", "No permit flag"],
      caveats: ["Crowd and access signals are inferred from public map tags; verify locally."],
      conditions_summary: "Soft coastal light, 6 mph wind, and clear visibility.",
      advice: "Azaiba Beach Park: falls within golden hour; soft weather suits portrait work.",
      permit_required: false,
      permit_notes: null,
      image_url: null,
      image_attribution: null,
      opening_hours: null,
    },
    {
      rank: 2,
      location_name: "Qurum Natural Park",
      latitude: 23.6146,
      longitude: 58.4892,
      distance_miles: 5.9,
      terrain_type: "urban park",
      best_window: {
        start_utc: new Date(Date.now() + 3600_000).toISOString(),
        end_utc: new Date(Date.now() + 5400_000).toISOString(),
      },
      light_phase: "golden_hour",
      score: 89,
      score_breakdown: { light: 100, weather: 86, crowd: 60, access: 88 },
      confidence: "medium",
      reason_tags: ["Golden-hour timing", "Clear visibility", "Low access friction"],
      caveats: ["Crowd and access signals are inferred from public map tags; verify locally."],
      conditions_summary: "Warm light, accessible terrain, and moderate crowd risk.",
      advice: "Qurum Natural Park: a strong backup if the coast is busy.",
      permit_required: false,
      permit_notes: null,
      image_url: null,
      image_attribution: null,
      opening_hours: "Mo-Su 06:00-22:00",
    },
  ],
};

type Fixture = typeof recommendationFixture | Record<string, unknown>;

async function routeRecommendation(page: Page, response: Fixture = recommendationFixture): Promise<void> {
  await page.route("**/api/recommendation", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(response) }),
  );
}

async function chooseDestination(page: Page, query: string, option: string | RegExp): Promise<void> {
  await page.getByRole("combobox", { name: "Destination" }).fill(query);
  await page.getByRole("option", { name: option }).first().click();
}

async function chooseActivity(page: Page, query: string, option: string | RegExp): Promise<void> {
  await page.getByRole("combobox", { name: "Activity" }).fill(query);
  await page.getByRole("option", { name: option }).first().click();
}

async function openAdvanced(page: Page): Promise<void> {
  const details = page.locator("details.advanced");
  if (!(await details.evaluate((element) => (element as HTMLDetailsElement).open))) {
    await page.getByText("Advanced options", { exact: true }).click();
  }
}

async function useCoordinates(page: Page, latitude: string, longitude: string): Promise<void> {
  await openAdvanced(page);
  await page.getByPlaceholder("37.7749").fill(latitude);
  await page.getByPlaceholder("-122.4194").fill(longitude);
  await page.getByRole("button", { name: "Use coordinates" }).click();
}

async function submitScout(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Find photography spots" }).click();
}

async function openFixtureScout(page: Page, response: Fixture = recommendationFixture): Promise<void> {
  await routeRecommendation(page, response);
  await page.goto("/");
  await chooseDestination(page, "Muscat", /^Muscat/);
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);
  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
}

test("first visit shows one focused search with no preset walls or coordinates", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Find your next shot." })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Destination" })).toHaveAttribute(
    "placeholder",
    "Where are you shooting?",
  );
  await expect(page.getByRole("combobox", { name: "Activity" })).toHaveAttribute("placeholder", "What are you shooting?");
  await expect(page.locator(".combobox__list:visible")).toHaveCount(0);
  await expect(page.getByPlaceholder("37.7749")).toBeHidden();
  await expect(page.locator("#steps")).toBeHidden();
  await expect(page.locator(".view .button--primary")).toHaveCount(1);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page).toHaveTitle(/Scout – Find photography locations/);
});

test("does not create duplicate untouched sessions from repeated New Scout clicks", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Scouts you run are saved here, on this device.")).toBeVisible();
  await expect(page.locator(".session-button")).toHaveCount(1);
  await expect(page.locator(".session-button").getByText("Try Muscat sunset scout")).toBeVisible();

  const newScout = page.locator("#new-session");
  await newScout.click();
  await newScout.click();
  await newScout.click();

  const drafts = await page.evaluate(
    () =>
      (JSON.parse(localStorage.getItem("scout:sessions") ?? "[]") as Array<{ location: { label: string } }>).filter(
        (session) => session.location.label === "Location pending",
      ).length,
  );
  expect(drafts).toBe(1);
  await expect(page.getByRole("combobox", { name: "Destination" })).toBeFocused();
});

test("filters saved scouts once there are enough to need it", async ({ page }) => {
  await page.addInitScript(() => {
    const sessions = ["Dubai", "Doha", "Salalah", "Tokyo", "London", "Oia"].map((city, index) => ({
      id: `seed-${index}`,
      createdAt: new Date(Date.now() - index * 60_000).toISOString(),
      location: { lat: 25, lng: 55, label: `${city}, Somewhere` },
      intent: "street photography",
      results: null,
      name: `Street photography · ${city}`,
    }));
    if (localStorage.getItem("scout:sessions") === null) {
      localStorage.setItem("scout:sessions", JSON.stringify(sessions));
    }
  });
  await page.goto("/");
  const search = page.getByPlaceholder("Search scouts");
  await expect(search).toBeVisible();
  await search.fill("Tokyo");
  await expect(page.locator(".session-button")).toHaveCount(1);
  await search.fill("no matching scout");
  await expect(page.getByText("No scouts match this search.")).toBeVisible();
});

test("scouts a curated city and sends the chosen activity", async ({ page }) => {
  await page.route("**/api/recommendation", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    expect(body.latitude).toBeCloseTo(25.2048, 4);
    expect(body.longitude).toBeCloseTo(55.2708, 4);
    expect(body.radius_miles).toBe(15);
    expect(body.shot_type).toBe("portrait");
    expect(body.intent).toBe("quiet portrait location with soft light shade and easy access");
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(recommendationFixture) });
  });
  await page.goto("/");
  await chooseDestination(page, "Dubai", /^Dubai United Arab Emirates City/);
  await expect(page.getByRole("combobox", { name: "Destination" })).toHaveValue("Dubai, United Arab Emirates");
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);
  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
  await expect(page.locator("#active-session-title")).toHaveText("Quiet portrait · Dubai");
  await expect(page.getByText("2 places for Quiet portrait near Dubai, United Arab Emirates.")).toBeVisible();
});

test("asks for a destination and an activity before searching", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/recommendation", (route) => {
    calls += 1;
    return route.abort();
  });
  await page.goto("/");
  await submitScout(page);
  await expect(page.getByText("Choose where you are shooting.")).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Destination" })).toBeFocused();
  await chooseDestination(page, "Muscat", /^Muscat/);
  await submitScout(page);
  await expect(page.getByText("Choose what you are shooting.")).toBeVisible();
  expect(calls).toBe(0);
});

test("keyboard users can pick a destination and an activity", async ({ page }) => {
  await routeRecommendation(page);
  await page.goto("/");
  const destination = page.getByRole("combobox", { name: "Destination" });
  await destination.fill("Salal");
  await expect(destination).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Enter");
  await expect(destination).toHaveValue("Salalah, Oman");
  // Focus moves on to the activity without covering the form with its list.
  const activity = page.getByRole("combobox", { name: "Activity" });
  await expect(activity).toBeFocused();
  await expect(activity).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("ArrowDown");
  await expect(activity).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Escape");
  await expect(activity).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(activity).toHaveValue("Scenic viewpoint");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
});

test("sets exact coordinates and renders photo-first recommendations", async ({ page }) => {
  await page.route("**/api/recommendation", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    expect(body.latitude).toBe(23.5791);
    expect(body.longitude).toBe(58.4026);
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(recommendationFixture) });
  });
  await page.goto("/");
  await useCoordinates(page, "23.5791", "58.4026");
  await expect(page.getByRole("combobox", { name: "Destination" })).toHaveValue("23.5791, 58.4026");
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);

  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Azaiba Beach Park, rank 1" })).toBeAttached();
  const first = page.locator("#recommendation-1");
  await expect(first.getByRole("heading", { name: "Azaiba Beach Park" })).toBeVisible();
  await expect(first.getByLabel("Scout match 96 out of 100")).toBeVisible();
  await expect(first.getByText("Golden-hour timing")).toBeVisible();
  await expect(first.getByText("No verified photo on the map")).toBeVisible();
  await expect(
    first.getByText("Falls within golden hour; soft weather suits portrait work.", { exact: true }),
  ).toBeVisible();
  await expect(first.getByRole("button", { name: "Plan Azaiba Beach Park" })).toBeVisible();
  await expect(first.getByRole("link", { name: "Directions to Azaiba Beach Park" })).toHaveAttribute(
    "href",
    /openstreetmap\.org\/directions\?to=23\.6019%2C58\.3912/,
  );

  await first.getByText("Why this score").click();
  await expect(first.getByText("Live weather")).toBeVisible();
  await expect(first.getByText("It is not a review rating or a probability.", { exact: false })).toBeVisible();
  await first.getByText("What to verify (1)").click();
  await expect(first.getByText("Crowd and access signals are inferred")).toBeVisible();
  await first.getByRole("button", { name: "More actions for Azaiba Beach Park" }).click();
  await expect(first.getByRole("menuitem", { name: "Copy report" })).toBeVisible();
  await expect(first.getByRole("menuitem", { name: "Download report" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(first.getByRole("menuitem", { name: "Copy report" })).toBeHidden();

  const resultScreenshot = await first.screenshot();
  expect(resultScreenshot.byteLength).toBeGreaterThan(1000);

  const shareLink = page.getByRole("link", { name: "Open share link" });
  await expect(page.getByRole("button", { name: "Copy share link" })).toBeVisible();
  const shareHref = await shareLink.getAttribute("href");
  expect(shareHref).toContain("?share=");
  await page.goto(shareHref ?? "/", { waitUntil: "domcontentloaded" });
  await expect(page).not.toHaveURL(/share=/);
  await expect(page.locator("#active-session-title")).toHaveText("Shared: Quiet portrait");
  await expect(page.locator("#recommendation-1").getByRole("heading", { name: "Azaiba Beach Park" })).toBeVisible();
});

test("shows verified map photos with credit and an honest gap otherwise", async ({ page }) => {
  const [first, second] = recommendationFixture.recommendations;
  await openFixtureScout(page, {
    ...recommendationFixture,
    recommendations: [
      {
        ...first!,
        image_url: "https://commons.wikimedia.org/wiki/Special:FilePath/Azaiba_beach.jpg",
        image_attribution: "Image from Wikimedia Commons",
      },
      { ...second!, image_url: "http://example.com/insecure.jpg", image_attribution: "Image from OpenStreetMap metadata" },
    ],
  });
  const photo = page.locator("#recommendation-1 .photo img");
  await expect(photo).toHaveAttribute(
    "src",
    "https://commons.wikimedia.org/wiki/Special:FilePath/Azaiba_beach.jpg?width=480",
  );
  await expect(photo).toHaveAttribute("alt", "Photo of Azaiba Beach Park");
  await expect(page.locator("#recommendation-1").getByRole("link", { name: "Wikimedia Commons" })).toHaveAttribute(
    "href",
    "https://commons.wikimedia.org/wiki/File:Azaiba_beach.jpg",
  );
  await expect(page.locator("#recommendation-2").getByText("No verified photo on the map")).toBeVisible();
});

test("credits looked-up photos to their author and licence page", async ({ page }) => {
  const [first, second] = recommendationFixture.recommendations;
  // The photo is made up. Serve a pixel: asked for it, Wikimedia answers with
  // an error and the page swaps the image for "Photo could not load".
  await page.route("https://thumb.wikimedia.org/**", (route) =>
    route.fulfill({
      contentType: "image/png",
      body: Buffer.from(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        "base64",
      ),
    }),
  );
  await openFixtureScout(page, {
    ...recommendationFixture,
    recommendations: [
      {
        ...first!,
        image_url: "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/Arch.jpg/960px-Arch.jpg",
        image_attribution: "Jane Doe, CC BY-SA 4.0, Wikimedia Commons",
        image_source_url: "https://commons.wikimedia.org/wiki/File:Arch.jpg",
        opening_hours: "Mo-Su 06:00-22:00",
      },
      second!,
    ],
  });
  const credit = page.locator("#recommendation-1").getByRole("link", { name: "Jane Doe, CC BY-SA 4.0, Wikimedia Commons" });
  await expect(credit).toHaveAttribute("href", "https://commons.wikimedia.org/wiki/File:Arch.jpg");
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await expect(page.locator(".plan-photo img")).toHaveAttribute(
    "src",
    "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/Arch.jpg/960px-Arch.jpg",
  );
  await expect(page.locator(".plan-photo").getByRole("link", { name: "Jane Doe, CC BY-SA 4.0, Wikimedia Commons" })).toBeVisible();
  await expect(page.locator(".plan-facts")).toContainText("Mo-Su 06:00-22:00 (from OpenStreetMap, not verified)");
});

test("shows recovery actions when live scout fails", async ({ page }) => {
  await page.route("**/api/recommendation", (route) =>
    route.fulfill({
      status: 502,
      contentType: "application/json",
      body: JSON.stringify({
        error: "Location search is temporarily unavailable. Try a more specific activity or smaller search radius.",
        code: "upstream_unavailable",
        retryable: true,
        recovery_hint: "Retry once, or use the bundled Muscat demo scout for a guaranteed product walkthrough.",
      }),
    }),
  );
  await page.goto("/");
  await useCoordinates(page, "23.5791", "58.4026");
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);

  await expect(page.getByRole("heading", { name: "Scout could not complete the live search." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry live scout" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Find photography spots" })).toBeEnabled();
  await page.getByRole("button", { name: "Open Muscat demo" }).click();

  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
  await expect(page.locator("#recommendation-1").getByRole("heading", { name: "Azaiba Beach Park" })).toBeVisible();
  await expect(page.locator(".source-notice").getByText("Demo fallback", { exact: true })).toBeVisible();
});

test("says Scout is busy instead of waiting forever", async ({ page }) => {
  await page.clock.install();
  // A server that accepts the search and never answers.
  await page.route("**/api/recommendation", () => {});
  await page.goto("/");
  await useCoordinates(page, "23.5791", "58.4026");
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);

  await page.clock.fastForward("00:10");
  await expect(page.getByRole("status").filter({ hasText: "slow right now. Still searching" })).toBeVisible();

  await page.clock.fastForward("00:40");
  await expect(page.getByRole("heading", { name: "Scout could not complete the live search." })).toBeVisible();
  await expect(page.locator(".recovery-panel")).toContainText("Scout is busy and did not answer in time.");
  await expect(page.getByRole("button", { name: "Find photography spots" })).toBeEnabled();
});

test("links the licences of the map and weather data on every screen", async ({ page }) => {
  // The line of credits must not make the first screen scroll on a laptop.
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/");
  await expect
    .poll(() => page.locator(".content").evaluate((element) => element.scrollHeight - element.clientHeight))
    .toBeLessThanOrEqual(0);

  await openFixtureScout(page);
  const credits = page.locator(".data-credits");
  const links: Array<[string, string]> = [
    ["OpenStreetMap contributors", "https://www.openstreetmap.org/copyright"],
    ["ODbL", "https://opendatacommons.org/licenses/odbl/1-0/"],
    ["Open-Meteo.com", "https://open-meteo.com/"],
    ["CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"],
  ];
  for (const [name, href] of links) {
    await expect(credits.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
  }
  await expect(credits).toBeInViewport();
  await page.setViewportSize({ width: 375, height: 700 });
  await expect(credits).toBeInViewport();
});

test("persists settings changes and applies them to units and time format", async ({ page }) => {
  await routeRecommendation(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Open settings" }).click();
  const settingsPanel = page.locator("#settings-panel");
  await expect(settingsPanel.getByRole("heading", { name: "Settings" })).toBeVisible();
  await expect(settingsPanel.getByRole("button", { name: "Close settings" })).toBeFocused();
  for (const title of ["Appearance", "Units and time", "Search preferences", "Saved data and privacy", "About and feedback"]) {
    await expect(settingsPanel.getByRole("heading", { name: title })).toBeVisible();
  }

  await settingsPanel.getByRole("button", { name: "Metric" }).click();
  await settingsPanel.getByRole("button", { name: "24h" }).click();
  await settingsPanel.getByRole("button", { name: "Dark" }).click();
  await settingsPanel.getByRole("button", { name: "Close settings" }).click();
  await expect(page.getByRole("button", { name: "Open settings" })).toBeFocused();

  await page.getByRole("button", { name: "Open settings" }).click();
  await expect(settingsPanel.getByRole("button", { name: "Metric" })).toHaveAttribute("aria-pressed", "true");
  await expect(settingsPanel.getByRole("button", { name: "24h" })).toHaveAttribute("aria-pressed", "true");
  await expect(settingsPanel.getByRole("button", { name: "Dark" })).toHaveAttribute("aria-pressed", "true");
  await settingsPanel.getByRole("button", { name: "Close settings" }).click();

  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await useCoordinates(page, "23.5791", "58.4026");
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);
  await expect(page.locator("#recommendation-1")).toContainText("6.0 km");
  await expect(page.locator("#recommendation-1")).toContainText(/\d{2}:\d{2} – \d{2}:\d{2}/);
  await expect(page.locator("#recommendation-1 .place__light")).not.toContainText(/AM|PM/);
});

test.describe("on a device that prefers dark", () => {
  test.use({ colorScheme: "dark" });

  test("new visitors still get the light theme; System follows the device", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    const lightBackground = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(lightBackground).toBe("rgb(255, 255, 255)");
    await page.getByRole("button", { name: "Open settings" }).click();
    await page.locator("#settings-panel").getByRole("button", { name: "System" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "system");
    const systemBackground = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(systemBackground).toBe("rgb(10, 10, 10)");
  });
});

test("deleting saved scouts asks first and keeps the example", async ({ page }) => {
  await openFixtureScout(page);
  await page.getByRole("button", { name: "Open settings" }).click();
  const settingsPanel = page.locator("#settings-panel");
  await expect(settingsPanel.getByText("1 saved scout on this device.")).toBeVisible();
  page.once("dialog", (dialog) => void dialog.accept());
  await settingsPanel.getByRole("button", { name: "Delete saved scouts" }).click();
  await expect(settingsPanel.getByText("0 saved scouts on this device.")).toBeVisible();
  await settingsPanel.getByRole("button", { name: "Close settings" }).click();
  await expect(page.getByRole("heading", { name: "Find your next shot." })).toBeVisible();
  await expect(page.locator(".session-button").getByText("Try Muscat sunset scout")).toBeVisible();
});

test("renders a useful empty state when the API returns no recommendations", async ({ page }) => {
  await openFixtureScout(page, { ...recommendationFixture, recommendations: [] }).catch(() => undefined);
  await expect(page.getByRole("heading", { name: "No recommendations found" })).toBeVisible();
  await expect(page.getByText("Try a wider radius or a different activity near Muscat, Oman.")).toBeVisible();
  await page.getByRole("button", { name: "Edit search" }).click();
  await expect(page.getByRole("combobox", { name: "Destination" })).toHaveValue("Muscat, Oman");
  await expect(page.getByRole("combobox", { name: "Activity" })).toHaveValue("Quiet portrait");
});

test("keeps the main scouting flow usable on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openFixtureScout(page);
  await expect(page.locator("#recommendation-1").getByRole("button", { name: "Plan Azaiba Beach Park" })).toBeVisible();
  await expect(page.getByText("Map of these places")).toBeVisible();
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  );
  expect(hasHorizontalOverflow).toBe(false);
});

test("turns a choice into a persistent field plan and usable exports", async ({ page }) => {
  await openFixtureScout(page);
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await expect(page.locator("#field-plan h1")).toBeFocused();
  await expect(page.locator("#field-plan")).toContainText("Not listed on the map. Check locally before you go.");
  await page.getByLabel("Shoot notes").fill("Bring 35mm lens; check water, light.");
  await page.getByLabel("Confirm access, opening hours and any permits").check();
  await expect(page.getByText("Saved on this device", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Shoot notes")).toHaveValue("Bring 35mm lens; check water, light.");
  await expect(page.getByLabel("Confirm access, opening hours and any permits")).toBeChecked();
  const calendarPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Add light window to calendar" }).click();
  const calendar = await calendarPromise;
  const calendarText = await readFile((await calendar.path())!, "utf8");
  expect(calendarText).toContain("BEGIN:VCALENDAR");
  expect(calendarText).toMatch(/DTSTART:\d{8}T\d{6}Z/);
  expect(calendarText).toContain("GEO:23.6019;58.3912");
  const unfolded = calendarText.split(String.fromCharCode(13, 10) + " ").join("");
  for (const line of calendarText.split(String.fromCharCode(13, 10)))
    expect(Buffer.byteLength(line)).toBeLessThanOrEqual(75);
  expect(unfolded).toContain("Bring 35mm lens\\; check water\\, light.");
  expect(calendarText.endsWith(String.fromCharCode(13, 10))).toBe(true);
  const briefPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download field brief" }).click();
  const brief = await briefPromise;
  const text = await readFile((await brief.path())!, "utf8");
  expect(text).toContain("- [x] Confirm access");
  expect(text).toContain("Bring 35mm lens");
  expect(text).toContain("Opening hours: Not listed on the map.");
  await page.getByRole("button", { name: "← Back to shortlist" }).click();
  const href = await page.getByRole("link", { name: "Open share link" }).getAttribute("href");
  const shared = Buffer.from(new URL(href!).searchParams.get("share")!, "base64url").toString("utf8");
  expect(shared).not.toContain("35mm");
  expect(JSON.parse(shared)).not.toHaveProperty("fieldPlan");
});

test("place detail shows mapped opening hours as unverified", async ({ page }) => {
  await openFixtureScout(page);
  await page.getByRole("button", { name: "Plan Qurum Natural Park", exact: true }).click();
  await expect(page.locator(".plan-facts")).toContainText("Mo-Su 06:00-22:00 (from OpenStreetMap, not verified)");
  await expect(page.getByRole("link", { name: "Get directions" })).toBeVisible();
});

test("changing a planned place resets location checks and keeps shoot notes", async ({ page }) => {
  const first = recommendationFixture.recommendations[0]!;
  await openFixtureScout(page, {
    ...recommendationFixture,
    recommendations: [first, { ...first, rank: 2, location_name: "Backup park", latitude: 23.62 }],
  });
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await page.getByLabel("Shoot notes").fill("Portrait series");
  await page.getByLabel("Check the actual route, parking and travel time").check();
  await page.getByRole("button", { name: "Shortlist", exact: true }).click();
  await page.getByRole("button", { name: "Plan Backup park", exact: true }).click();
  await expect(page.locator("#field-plan h1")).toHaveText("Backup park");
  await expect(page.getByLabel("Check the actual route, parking and travel time")).not.toBeChecked();
  await expect(page.getByLabel("Shoot notes")).toHaveValue("Portrait series");
});

test("live destination lookup merges with curated places and supports new origins", async ({ page }) => {
  await page.route("**/api/destinations?*", (route) => {
    const query = new URL(route.request().url()).searchParams.get("q");
    const places =
      query === "dub"
        ? [
            { name: "Dubai", region: "Dubai, United Arab Emirates", latitude: 25.26, longitude: 55.29, kind: "City" },
            { name: "Dublin", region: "Leinster, Ireland", latitude: 53.35, longitude: -6.26, kind: "City" },
          ]
        : [{ name: "Tampa", region: "Florida, United States", latitude: 27.95, longitude: -82.46, kind: "City" }];
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(places.map((place) => ({ ...place, description: "OpenStreetMap search result", tags: [], featured: false }))),
    });
  });
  await routeRecommendation(page);
  await page.goto("/");
  const destination = page.getByRole("combobox", { name: "Destination" });
  await destination.fill("Dub");
  await expect(page.getByRole("option", { name: /^Dublin Leinster, Ireland City/ })).toBeVisible();
  // The live Dubai duplicates the curated one and is not listed twice.
  await expect(page.getByRole("option", { name: /^Dubai/ })).toHaveCount(1);

  await chooseDestination(page, "Tampa", /^Tampa Florida, United States City/);
  await chooseActivity(page, "street", /^Street photography/);
  await submitScout(page);
  await expect(page.locator("#active-session-title")).toHaveText("Street photography · Tampa");
  await page.getByRole("button", { name: "Edit search" }).click();
  await expect(destination).toHaveValue("Tampa, Florida, United States");
});

test("destination search explains when live lookup is unavailable", async ({ page }) => {
  await page.route("**/api/destinations?*", (route) =>
    route.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ error: "down" }) }),
  );
  await page.goto("/");
  await page.getByRole("combobox", { name: "Destination" }).fill("Jakarta");
  await expect(page.getByText("Live search is unavailable. Use your location or enter coordinates")).toBeVisible();
});

test("mobile navigation and settings trap focus and close with Escape", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Open sessions" }).click();
  await expect(page.getByRole("dialog", { name: "Scout sessions" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Open sessions" })).toBeFocused();
  await page.getByRole("button", { name: "Open sessions" }).click();
  await page.getByRole("button", { name: "Open settings" }).click();
  await expect(page.getByRole("dialog", { name: "Settings" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Close settings" })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  expect(await page.evaluate(() => document.activeElement?.closest("#settings-panel") !== null)).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Settings" })).not.toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("old result warnings prevent exporting a passed light window", async ({ page }) => {
  const old = {
    ...recommendationFixture,
    generated_at: "2020-01-01T00:00:00Z",
    recommendations: recommendationFixture.recommendations.map((item) => ({
      ...item,
      best_window: { start_utc: "2020-01-01T01:00:00Z", end_utc: "2020-01-01T02:00:00Z" },
    })),
  };
  await openFixtureScout(page, old);
  await expect(page.getByText("This is a saved result.", { exact: false })).toBeVisible();
  await page.locator("#recommendation-1").getByText("Why this score").click();
  await expect(page.locator("#recommendation-1").getByText("Saved weather", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await expect(page.getByRole("button", { name: "Add light window to calendar" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Refresh live recommendations" })).toBeVisible();
});

test("editing priorities refreshes the search without losing shoot notes", async ({ page }) => {
  let count = 0;
  await page.route("**/api/recommendation", async (route) => {
    const body = route.request().postDataJSON() as Record<string, unknown>;
    count++;
    if (count === 2) {
      expect(body.radius_miles).toBe(5);
      expect(body.travel_style).toBe("family");
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(recommendationFixture) });
  });
  await page.goto("/");
  await chooseDestination(page, "Muscat", /^Muscat/);
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await submitScout(page);
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await page.getByLabel("Shoot notes").fill("Keep this composition idea");
  await page.getByLabel("Recheck weather before leaving").check();
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await openAdvanced(page);
  await page.getByLabel("Search radius (mi)").fill("5");
  await page.getByLabel("Prioritize").selectOption("family");
  await expect(page.locator(".advanced__state")).toHaveText("5 mi radius · Family outing");
  await submitScout(page);
  await expect(page.getByRole("button", { name: "Plan", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Plan Azaiba Beach Park", exact: true }).click();
  await expect(page.getByLabel("Shoot notes")).toHaveValue("Keep this composition idea");
  await expect(page.getByLabel("Recheck weather before leaving")).not.toBeChecked();
  expect(count).toBe(2);
});

function zonedFixture(timezone: string | undefined, windows: ReadonlyArray<readonly [string, string]>) {
  const first = recommendationFixture.recommendations[0]!;
  const { timezone: _omit, ...withoutZone } = recommendationFixture;
  return {
    ...withoutZone,
    ...(timezone === undefined ? {} : { timezone }),
    recommendations: windows.map(([start_utc, end_utc], index) => ({
      ...first,
      rank: index + 1,
      location_name: `Place ${index + 1}`,
      latitude: first.latitude + index * 0.01,
      best_window: { start_utc, end_utc },
    })),
  };
}

test.describe("viewed from California", () => {
  test.use({ timezoneId: "America/Los_Angeles", locale: "en-US" });

  test("shows Jakarta light windows in Jakarta time with the viewer's time alongside", async ({ page }) => {
    await openFixtureScout(
      page,
      zonedFixture("Asia/Jakarta", [
        ["2027-01-05T10:41:00Z", "2027-01-05T11:20:00Z"],
        // 03:00 on Jan 6 in Jakarta is still noon on Jan 5 in California.
        ["2027-01-05T20:00:00Z", "2027-01-05T20:40:00Z"],
      ]),
    );
    await expect(page.getByText("Times are local to the destination (Asia/Jakarta)", { exact: false })).toBeVisible();
    const first = page.locator("#recommendation-1");
    await expect(first).toContainText("Tue, Jan 5, 5:41 PM – 6:20 PM GMT+7");
    await expect(first).toContainText("Tue, Jan 5, 2:41 AM – 3:20 AM PST your time");
    const second = page.locator("#recommendation-2");
    await expect(second).toContainText("Wed, Jan 6, 3:00 AM – 3:40 AM GMT+7");
    await expect(second).toContainText("Tue, Jan 5, 12:00 PM – 12:40 PM PST your time");

    await page.getByRole("button", { name: "Plan Place 1", exact: true }).click();
    await expect(page.locator("#field-plan")).toContainText("Tue, Jan 5, 5:41 PM – 6:20 PM GMT+7");
    await expect(page.locator("#field-plan")).toContainText("2:41 AM – 3:20 AM PST on this device");
  });

  test("labels saved results without a time zone as device time", async ({ page }) => {
    await openFixtureScout(page, zonedFixture(undefined, [["2027-01-05T10:41:00Z", "2027-01-05T11:20:00Z"]]));
    await expect(page.getByText("Times are in your time zone (America/Los_Angeles)", { exact: false })).toBeVisible();
    await expect(page.locator("#recommendation-1")).toContainText("Tue, Jan 5, 2:41 AM – 3:20 AM PST");
    await expect(page.locator("#recommendation-1")).not.toContainText("your time");
  });
});

test.describe("viewed from Tokyo", () => {
  test.use({ timezoneId: "Asia/Tokyo", locale: "en-US" });

  test("follows daylight saving at the destination", async ({ page }) => {
    await openFixtureScout(
      page,
      zonedFixture("America/New_York", [
        // New York moves to EDT at 07:00 UTC on 14 March 2027.
        ["2027-03-13T23:00:00Z", "2027-03-13T23:30:00Z"],
        ["2027-03-14T23:00:00Z", "2027-03-14T23:30:00Z"],
      ]),
    );
    await expect(page.locator("#recommendation-1")).toContainText("Sat, Mar 13, 6:00 PM – 6:30 PM EST");
    await expect(page.locator("#recommendation-2")).toContainText("Sun, Mar 14, 7:00 PM – 7:30 PM EDT");
    await expect(page.locator("#recommendation-2")).toContainText("Mon, Mar 15, 8:00 AM – 8:30 AM GMT+9 your time");
  });
});

test("metric settings show and send the radius in kilometres", async ({ page }) => {
  let radius: unknown;
  await page.route("**/api/recommendation", async (route) => {
    radius = (route.request().postDataJSON() as { radius_miles?: unknown }).radius_miles;
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(recommendationFixture) });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Open settings" }).click();
  const settingsPanel = page.locator("#settings-panel");
  await settingsPanel.getByRole("button", { name: "Metric" }).click();
  await expect(settingsPanel.getByLabel("Default search radius in kilometres")).toHaveValue("24");
  await expect(settingsPanel.getByText("24 km")).toBeVisible();
  await settingsPanel.getByRole("button", { name: "Close settings" }).click();

  await chooseDestination(page, "Muscat", /^Muscat/);
  await chooseActivity(page, "portrait", /^Quiet portrait/);
  await openAdvanced(page);
  await expect(page.getByLabel("Search radius (km)")).toHaveValue("24");
  await page.getByLabel("Search radius (km)").fill("8");
  await submitScout(page);
  await expect(page.getByRole("heading", { name: "Compare your shortlist" })).toBeVisible();
  expect(radius).toBe(4.97);
  await expect(page.locator("#recommendation-1")).toContainText("6.0 km");
});
