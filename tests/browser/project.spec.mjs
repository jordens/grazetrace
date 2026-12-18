/* global map */
import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";

test.beforeEach(async ({ context, baseURL }) => {
  await context.route(/^https?:/, (route) =>
    new URL(route.request().url()).origin === baseURL
      ? route.continue()
      : route.abort(),
  );
});

test("Scout shows progress while the event track is pending", async ({
  page,
}) => {
  await page.goto("/");
  const scout = page.getByRole("link", { name: "Scout", exact: true }).first();
  // Observe the outgoing page while the incoming document is still pending.
  const feedback = page.locator("output.progress").evaluate(
    (status) =>
      new Promise((resolve) => {
        new MutationObserver(() => {
          if (status.checkVisibility()) resolve(status.textContent);
        }).observe(status, { childList: true });
      }),
  );
  const pending = new Promise((resolve) => page.route("**/*?scout", resolve));
  const opening = scout.click();
  const route = await pending;
  try {
    await expect(feedback).resolves.toContain("scouting track");
  } finally {
    await route.continue();
  }
  await opening;
  await expect(
    page.getByRole("button", { name: "Calculate station array" }),
  ).toBeVisible();
  await page.goBack();
  await expect(page.locator("output.progress")).toBeEmpty();
});

test("target and ISO UTC open Scout without coordinates", async ({ page }) => {
  await page.goto("/new");
  await page
    .getByLabel("Target", { exact: true })
    .fill(await page.locator("#known option").first().textContent());
  const utc = page.getByLabel("Approximate graze time");
  await utc.fill("2026-02-30 02:15");
  await page.getByRole("button", { name: "Scout", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("valid UTC date");
  await utc.fill("2026-12-30 02:15");
  await page.getByRole("button", { name: "Scout", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Calculate station array" }),
  ).toBeVisible();
});

test("download-only workbenches return the project to its owner", async ({
  page,
}) => {
  test.skip(!process.env.GRAZETRACE_DOWNLOAD_ONLY);
  await page.goto("/berlin?scout");
  await page.getByLabel("Stations", { exact: true }).fill("2");
  const dirty = page.getByText("Unsaved changes", { exact: true });
  await expect(dirty).toBeVisible();
  await page.getByLabel("Lunar terrain").selectOption("global");
  await page.getByRole("button", { name: "Calculate station array" }).click();
  await expect(page.locator("#coordinates tr")).toHaveCount(2, {
    timeout: 45_000,
  });
  await expect(dirty).toBeVisible();
  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download project" }).click();
  const download = await saved;
  expect(download.suggestedFilename()).toMatch(/\.project\.json$/);
  const project = JSON.parse(await readFile(await download.path(), "utf8"));
  await expect(dirty).toHaveCount(0);
  const height = page.getByLabel(/Aperture height/);
  await height.fill(String(Number(await height.inputValue()) + 1));
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(dirty).toBeVisible({ timeout: 45_000 });
  const leave = page.waitForEvent("dialog").then(async (dialog) => {
    expect(dialog.type()).toBe("beforeunload");
    await dialog.dismiss();
  });
  await Promise.all([
    leave,
    page.getByRole("link", { name: "Events", exact: true }).click(),
  ]);
  expect(project.array_reference.latitude).toBeDefined();
  expect(
    (
      await page.request.post("/save-project", {
        data: { event: project, binding: {} },
      })
    ).status(),
  ).toBe(404);
});

test("an uploaded annual table scouts across midnight and the date line", async ({
  page,
}) => {
  const table = `Grazing Occultations Jan. 01 - Dec. 31, 2019
# 1: DEC. 31, 2019  STAR:    MOON: 30% SUNLIT, WAXING
 SOUTHERN LIMIT GRAZE   SAO 138464, MAG. 5.6
EAST LONG.  NORTH LAT. UNIVERS.TIME
 179 30 0   -15 0 0   23 59 59   20 180 1.7 -11 170 12DA
-179 30 0   -15 0 0    0  0  3   40 181 1.8 -12 171 13DA`;
  await page.goto("/");
  const companion = table
    .slice(table.indexOf("# 1:"))
    .replace("# 1:", "# 2:")
    .replace("EAST LONG.", "STAR IS DOUBLE\nEAST LONG.");
  const gap = companion.replace("# 2:", "# 3:").replaceAll("179 30", "179 00");
  const bytes = Buffer.from(
    "\ufeff" + [table, companion, gap].join("\n").replaceAll("\n", "\r\n"),
  );
  await page
    .getByLabel("Open a project or published prediction")
    .setInputFiles({
      name: "archive.txt",
      mimeType: "text/plain",
      buffer: bytes,
    });
  await page.getByLabel("Min. Moon altitude").fill("35");
  await page.getByLabel("Min. Moon altitude").press("Tab");
  await expect(page.locator("#position")).toContainText(
    "2020-01-01 00:00:02 UTC · -15.000°, -179.750°",
  );
  await expect(page.locator("#catalogue option:checked")).toContainText(
    "Gaia DR3 3599492076508072704",
  );
  await page.locator("#events").selectOption({ index: 1 });
  await expect(page.locator("#catalogue")).toHaveValue("");
  await expect(page.locator("#companion")).toContainText("STAR IS DOUBLE");
  await page.evaluate(() => {
    // Both published endpoints lie outside this view, but the track crosses it.
    map.setView([-15, 180.35], 14, { animate: false });
  });
  await expect(page.locator("#events option")).toHaveCount(2);
  await expect(page.locator("#events")).toHaveJSProperty("selectedIndex", 1);
  await page.goto("/");
  await page
    .getByLabel("Open a project or published prediction")
    .setInputFiles({
      name: "renamed.txt",
      mimeType: "text/plain",
      buffer: bytes,
    });
  await expect(page.locator("#events")).toHaveJSProperty("selectedIndex", 1);
  await expect(page.getByLabel("Min. Moon altitude")).toHaveValue("35");
  expect(await page.evaluate(() => map.getZoom())).toBe(14);
  await page.evaluate(() => {
    map.panTo([-12, 180.35], { animate: false });
  });
  await expect(page.locator("#events option")).toHaveCount(0);
  await page.evaluate(() => {
    map.panTo([-15, 180.35], { animate: false });
  });
  await page.locator("#events").selectOption({ index: 0 });
  await page.route("**/plan", (route) =>
    route.fulfill({ contentType: "text/plain", body: "ok" }),
  );
  const submitted = page.waitForRequest(
    (r) => r.method() === "POST" && new URL(r.url()).pathname === "/plan",
  );
  await page.getByRole("button", { name: "Scout this stretch" }).click();
  const project = JSON.parse(
    new URLSearchParams((await submitted).postData()).get("plan"),
  );
  expect(project.published_path.sha256).toBe(
    createHash("sha256").update(bytes).digest("hex"),
  );
  expect(project.published_path.number).toBe(1);
});

test("a stale scout recovers the array size after the latest edit", async ({
  page,
  context,
  baseURL,
}) => {
  test.skip(Boolean(process.env.GRAZETRACE_DOWNLOAD_ONLY));
  const event = JSON.parse(await readFile("events/berlin.json", "utf8"));
  const saved = await page.request.post("/save-project", {
    headers: { Origin: baseURL },
    data: { event, binding: {} },
  });
  const { key, path } = await saved.json();
  const url = "/projects/" + key;
  await page.goto(url);
  const second = await context.newPage();
  await second.goto(url);
  await page.getByLabel("Stations", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Save project" }).click();
  await expect(page.getByText(/^Saved .*\.project\.json$/)).toBeVisible();
  const save = second.getByRole("button", { name: "Save project" });
  const recover = second.getByRole("button", { name: "Download a copy" });
  await save.click();
  await expect(recover).toBeVisible();
  await second.getByLabel("Stations", { exact: true }).fill("3");
  await expect(recover).toHaveCount(0);
  await save.click();
  const download = second.waitForEvent("download");
  await recover.click();
  const copy = JSON.parse(
    await readFile(await (await download).path(), "utf8"),
  );
  expect(copy.station_count).toBe(3);
  expect(JSON.parse(await readFile(path, "utf8")).station_count).toBe(2);
});

test("a saved scouting choice reopens and produces a reusable station project", async ({
  page,
}) => {
  let projectPath;
  async function saveAndOpen() {
    await page.getByRole("button", { name: "Save project" }).click();
    await expect(page.getByText(/^Saved .*\.project\.json$/)).toBeVisible();
    const path = new URL(page.url()).pathname;
    if (projectPath) expect(path).toBe(projectPath);
    projectPath = path;
    await page.goto("/");
    await page.locator(`a[href="${path}"]`).click();
  }

  await page.goto("/");
  await page.getByRole("link", { name: "New project" }).click();
  await page
    .getByLabel("Target")
    .fill(await page.locator("#known option").first().textContent());
  await page.getByLabel("Approximate graze time").fill("2026-12-30T02:15");
  await page.getByLabel("Latitude").fill("52.32");
  await page.getByLabel("Longitude").fill("13.16");
  await page.getByText("Scouting height", { exact: true }).click();
  await page.getByLabel("Height above WGS84 ellipsoid").fill("80");
  // Enter the scouting choices before the map script arrives, as on a slow connection.
  await page.route(
    "**/static/scout.js",
    async (route) => {
      try {
        await page.getByLabel("Stations", { exact: true }).fill("1");
        await page.getByLabel("Lunar terrain").selectOption("global");
      } finally {
        await route.continue();
      }
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Scout", exact: true }).click();
  await saveAndOpen();
  await expect(page.getByLabel("Stations", { exact: true })).toHaveValue("1");
  await expect(page.getByLabel("Lunar terrain")).toHaveValue("global");
  await page.getByRole("button", { name: "Calculate station array" }).click();
  const stations = page.locator("#sites-table tbody tr");
  await expect(stations).toHaveCount(1, { timeout: 45_000 });
  const form = page.locator("#station-edit");
  const coordinates = form.getByRole("spinbutton");
  const aperture = form.getByLabel(/Aperture height/);
  const longitude = form.getByLabel(/Longitude/);
  const initialLongitude = await longitude.inputValue();
  const editedLongitude = (Number(initialLongitude) + 0.0001).toFixed(5);
  await longitude.fill(editedLongitude);
  await expect(page.locator("#plan-exports")).toHaveJSProperty("inert", true);
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(longitude).toHaveValue(initialLongitude);
  await longitude.fill(editedLongitude);
  await aperture.fill("84.42");
  await expect(
    stations.first().locator('[data-coordinate="height"]'),
  ).toHaveText("84.42");
  await page.route(
    new URL(page.url()).pathname,
    (route) => route.fulfill({ status: 502, body: "Terrain unavailable" }),
    { times: 1 },
  );
  await form.getByRole("button", { name: "Apply" }).click();
  await expect(
    page.getByText(/Could not update prediction.*Terrain unavailable/),
  ).toBeVisible();
  await expect(longitude).toHaveValue(editedLongitude);
  await expect(page.locator("#plan-exports")).toHaveJSProperty("inert", true);
  await form.getByRole("button", { name: "Apply" }).click();
  await expect(page.locator("#sites-table")).not.toHaveAttribute("inert", "", {
    timeout: 45_000,
  });
  await saveAndOpen();
  await page
    .getByRole("button", { name: "Recalculate and edit stations" })
    .click();
  await expect(longitude).toHaveValue(editedLongitude, { timeout: 45_000 });
  await expect(aperture).toHaveValue("84.42");
  await expect(
    page.getByRole("columnheader", { name: "Height shift (s)" }),
  ).toHaveCount(0);
  const pin = page.locator("#map .station-pin").first();
  await pin.scrollIntoViewIfNeeded();
  const bounds = await pin.boundingBox();
  const x = bounds.x + bounds.width / 2;
  const y = bounds.y + bounds.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 24, y, { steps: 4 });
  await page.mouse.up();
  await expect(longitude).not.toHaveValue(editedLongitude, { timeout: 45_000 });
  await expect(page.getByText(/· Unsaved changes$/)).toBeVisible();
  const leave = page.waitForEvent("dialog").then(async (dialog) => {
    expect(dialog.type()).toBe("beforeunload");
    await dialog.dismiss();
  });
  await Promise.all([
    leave,
    page.getByRole("link", { name: "Events", exact: true }).click(),
  ]);
  await expect(stations).toHaveCount(1);
  await expect(aperture).toHaveValue("84.42");
  const savedCoordinates = await coordinates.evaluateAll((inputs) =>
    inputs.map((input) => input.value),
  );
  await saveAndOpen();
  await expect(
    page.getByRole("heading", { name: "Issued prediction" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Recalculate and edit stations" })
    .click();
  await expect(stations).toHaveCount(1, { timeout: 45_000 });
  expect(
    await coordinates.evaluateAll((inputs) =>
      inputs.map((input) => input.value),
    ),
  ).toEqual(savedCoordinates);

  const addStation = page.getByRole("button", {
    name: "Add station",
    exact: true,
  });
  const firstPin = page.locator(".station-pin").first();
  const start = await firstPin.evaluate((pin) => pin.getBoundingClientRect().x);
  const map = page.locator("#map");
  await map.focus();
  await page.keyboard.press("ArrowRight");
  await expect
    .poll(() => firstPin.evaluate((pin) => pin.getBoundingClientRect().x))
    .toBeLessThan(start - 20);
  await page.getByRole("button", { name: "Fit stations" }).click();
  await expect
    .poll(() => firstPin.evaluate((pin) => pin.getBoundingClientRect().x))
    .toBeCloseTo(start, 0);
  await addStation.click();
  await page.keyboard.press("Escape");
  await expect(addStation).toHaveAttribute("aria-pressed", "false");
  await addStation.click();
  await page.getByRole("button", { name: "Fit stations" }).click();
  await expect(addStation).toHaveAttribute("aria-pressed", "true");
  const added = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" && response.url() === page.url(),
  );
  await map.click({ position: { x: 125, y: 145 } });
  const { stations: array } = await (await added).json();
  expect(array.find((site) => site.name === "A").height_source).toBe("manual");
  expect(array.find((site) => site.name === "B").height_source).not.toBe(
    "manual",
  );
  await expect(stations).toHaveCount(2, { timeout: 45_000 });
  const selectedPosition = page.locator('#coordinates tr[aria-current="true"]');
  const selectedContacts = page.locator('#contacts tbody[aria-current="true"]');
  await expect(selectedPosition).toHaveAttribute("data-station", "B");
  await expect(selectedContacts).toHaveAttribute("data-station", "B");
  const pinA = page.locator('.station-pin[title="A"]');
  await pinA.scrollIntoViewIfNeeded();
  const position = await pinA.boundingBox();
  const transform = () => pinA.evaluate((pin) => pin.style.transform);
  const original = await transform();
  const lonA = page.locator(
    '#coordinates [data-station="A"] [data-coordinate="longitude"]',
  );
  const originalLongitude = await lonA.textContent();
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  await page.route(
    new URL(page.url()).pathname,
    async (route) => {
      await held;
      await route.fulfill({ status: 503, body: "Prediction unavailable" });
    },
    { times: 1 },
  );
  await page.mouse.move(position.x + 16, position.y + 16);
  await page.mouse.down();
  await page.mouse.move(position.x + 48, position.y + 16, { steps: 4 });
  const dropped = await transform();
  await page.mouse.up();
  try {
    await expect(selectedContacts).toHaveAttribute("data-station", "A");
    await expect(selectedPosition).toHaveAttribute("data-station", "A");
    await expect(page.locator("#map")).toHaveJSProperty("inert", false);
    await expect(page.locator(".progress")).toHaveText(
      "Calculating station A…",
    );
    expect(await transform()).toBe(dropped);
    expect(dropped).not.toBe(original);
    expect(await lonA.textContent()).not.toBe(originalLongitude);
  } finally {
    release();
  }
  await expect(page.locator("#edit-status")).toContainText("Apply to retry");
  expect(await transform()).toBe(dropped);
  await form.getByRole("button", { name: "Cancel" }).click();
  expect(await transform()).toBe(original);
  await expect(lonA).toHaveText(originalLongitude);
  await expect(selectedContacts).toHaveAttribute("data-station", "B");
  await expect(selectedPosition).toHaveAttribute("data-station", "B");
  await expect(
    page.locator('#coordinates [data-station="A"] [data-coordinate="height"]'),
  ).toHaveText("84.42");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Remove station B" }).click();
  await expect(stations).toHaveCount(1, { timeout: 45_000 });
  await expect(
    page.getByRole("button", { name: "Remove station A" }),
  ).toHaveCount(0);
  await expect(aperture).toHaveValue("84.42");
  await expect(
    page.getByRole("button", { name: "Scout a new array" }),
  ).toBeVisible();
});

test("station revisits reuse the report until the array changes", async ({
  page,
}) => {
  const event = JSON.parse(await readFile("events/berlin.json", "utf8"));
  const project = {
    ...event,
    terrain: "ldem_16.lbl",
    stations: [
      { ...event.reference, name: "A" },
      {
        ...event.reference,
        name: "B",
        latitude: 52.321,
        height_source: "manual",
      },
    ],
    active_station: "A",
  };
  await page.goto("/");
  const picker = page.getByLabel("Open a project or published prediction");
  await picker.setInputFiles({
    name: "incomplete.json",
    mimeType: "application/json",
    buffer: Buffer.from("{}"),
  });
  await expect(page.getByRole("alert")).toContainText(
    "Missing Grazetrace project fields",
  );
  await picker.setInputFiles({
    name: "array.project.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(project)),
  });
  const select = async (name) => {
    const row = page.locator(`#coordinates [data-station="${name}"]`);
    if (name === "A") await row.getByRole("link").press("Enter");
    else await row.locator('[data-coordinate="latitude"]').click();
    await expect(
      row.getByRole("button", { name: "Remove station " + name }),
    ).toBeVisible({ timeout: 45_000 });
    await expect(
      page.locator('#contacts tbody[aria-current="true"]'),
    ).toHaveAttribute("data-station", name);
  };
  await expect(
    page.getByRole("button", { name: "Remove station A" }),
  ).toBeVisible({
    timeout: 45_000,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  const longitude = page.locator(
    '#coordinates [data-station="B"] [data-coordinate="longitude"]',
  );
  await longitude.scrollIntoViewIfNeeded();
  const cell = await longitude.boundingBox();
  await page.mouse.move(cell.x + 2, cell.y + cell.height / 2);
  await page.mouse.down();
  await page.mouse.move(cell.x + cell.width - 3, cell.y + cell.height / 2, {
    steps: 5,
  });
  await page.mouse.up();
  expect(await page.evaluate(() => getSelection().toString())).toContain(".");
  await expect(page.locator("#coordinates tr[aria-current]")).toHaveAttribute(
    "data-station",
    "A",
  );
  let posts = 0;
  let terrainRequests = 0;
  const endpoint = new URL("/plan", page.url()).href;
  page.on("request", (request) => {
    if (
      request.method() === "POST" &&
      [endpoint, endpoint + "?station"].includes(request.url())
    )
      posts++;
    if (
      request.url() === endpoint + "?terrain-map" &&
      request.postDataJSON().active_station === "B"
    )
      terrainRequests++;
  });
  await select("B");
  const terrain = page.locator("#lunar-terrain");
  await terrain.scrollIntoViewIfNeeded();
  await expect(terrain.getByRole("img").first()).toBeVisible({
    timeout: 45_000,
  });
  await select("A");
  await select("B");
  await terrain.scrollIntoViewIfNeeded();
  await expect(terrain.getByRole("img").first()).toBeVisible();
  expect(terrainRequests).toBe(1);
  expect(posts).toBe(1);
  await expect(page.getByText(/· Unsaved changes$/)).toHaveCount(0);
  const height = page.getByLabel(/Aperture height/);
  await height.fill("100.026");
  await height.press("Enter");
  await expect(page.locator("#sites-table")).toHaveJSProperty("inert", false, {
    timeout: 45_000,
  });
  await select("A");
  expect(posts).toBe(3);
  await expect(
    page.locator('#coordinates [data-station="B"] [data-coordinate="height"]'),
  ).toHaveText("100.03");
  await expect(page.getByText(/· Unsaved changes$/)).toBeVisible();
  await select("B");
  await height.fill(String(event.reference.height));
  await height.press("Enter");
  await expect(page.getByText(/· Unsaved changes$/)).toHaveCount(0, {
    timeout: 45_000,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(
    page.getByRole("button", { name: "Download field sheet for station B" }),
  ).toBeVisible();
  await expect(page.locator("#coordinates input")).toHaveCount(0);
});

test("an issued station selection preserves the archived download", async ({
  page,
}) => {
  const bytes = await readFile("events/berlin.project.json");
  const project = JSON.parse(bytes);
  await page.goto("/");
  await page
    .getByLabel("Open a project or published prediction")
    .setInputFiles({
      name: "issued.project.json",
      mimeType: "application/json",
      buffer: bytes,
    });
  const last = page.locator("#coordinates input").last();
  for (const site of project.stations) {
    const row = page.getByRole("row").filter({
      has: page.getByRole("radio", { name: site.name, exact: true }),
    });
    await expect(
      row.getByRole("cell", {
        name: site.height.toFixed(2) + " · DGM1",
        exact: true,
      }),
    ).toBeVisible();
  }
  await expect(page.locator("#elevation-data")).toContainText("BKG GCG2016");
  await expect(page.locator("#elevation-data")).toContainText("dl-de/by-2-0");
  await page.locator("#coordinates tr").last().locator("td").nth(1).click();
  await expect(last).toBeChecked();
  await expect(
    page.locator('#contacts tbody[aria-current="true"]'),
  ).toHaveAttribute("data-station", await last.inputValue());
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download issued project" }).click();
  expect(
    JSON.parse(await readFile(await (await download).path(), "utf8")),
  ).toEqual(project);
});

test("a prepared prediction can update its astronomy and keep its array and campaign pressure", async ({
  page,
}) => {
  const event = JSON.parse(await readFile("events/berlin.json", "utf8"));
  const pressure = {
    hpa: 990,
    height: 80,
    latitude: 52.32,
    longitude: 13.16,
    utc: event.epoch,
  };
  const prediction = {
    inputs: {
      event: {
        ...event,
        stations: [{ name: "Earlier", ...event.reference }],
        terrain: "ldem_16.lbl",
        pressure_reading: pressure,
        astronomy_sha256: { "finals2000A.all": "previous edition" },
        iers_data_version: "archived",
      },
    },
    epoch: event.epoch,
    stations: [{ name: "North", ...event.reference }],
    active_station: "North",
  };
  await page.goto("/");
  await page
    .getByLabel("Open a project or published prediction")
    .setInputFiles({
      name: "prediction.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(prediction)),
    });
  await expect(
    page.getByRole("heading", { name: "Astronomical inputs changed" }),
  ).toBeVisible();
  await expect(
    page.getByText(/The project used astropy-iers-data archived/),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Recalculate with installed astronomy" })
    .click();
  await expect(page.getByLabel(/Aperture height/)).toBeVisible({
    timeout: 45_000,
  });
  await expect(page.getByText(/· Unsaved changes$/)).toBeVisible();
  const saved = page.waitForResponse((response) =>
    response.url().endsWith("/save-project"),
  );
  await page.getByRole("button", { name: "Save project" }).click();
  const project = JSON.parse(
    await readFile((await (await saved).json()).path, "utf8"),
  );
  expect(project.pressure_reading).toEqual(pressure);
  expect(project.astronomy_sha256["de440s.bsp"]).toMatch(/^[a-f0-9]{64}$/);
  expect(project.iers_data_version).not.toBe("archived");
  await expect(page.getByText(/· Unsaved changes$/)).toHaveCount(0);
  expect(project.stations.map((site) => site.name)).toEqual(["North"]);
  await expect(page).toHaveURL(/\/projects\//);
  const savedPath = new URL(page.url()).pathname;
  const terrain = page.locator("#lunar-terrain");
  await expect(terrain.locator("img")).toHaveCount(0);
  await page.route(
    "**/*?terrain-map",
    (route) =>
      route.fulfill({ status: 503, body: "Terrain temporarily unavailable" }),
    { times: 1 },
  );
  await page.getByRole("link", { name: "Lunar terrain", exact: true }).click();
  await expect(terrain.getByText(/Could not draw lunar terrain/)).toBeVisible();
  await terrain
    .getByRole("button", { name: "Show terrain for station North" })
    .click();
  await expect(terrain.getByRole("img")).toBeVisible({ timeout: 45_000 });
  await page.getByRole("button", { name: "Scout a new array" }).click();
  await expect(
    page.getByRole("button", { name: "Calculate replacement array" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Save project" })).toHaveCount(
    0,
  );
  await page.goto(savedPath);
  await page
    .getByRole("button", { name: "Recalculate and edit stations" })
    .click();
  const aperture = page.getByLabel(/Aperture height/);
  await expect(aperture).toHaveValue(project.stations[0].height.toFixed(2));
});
