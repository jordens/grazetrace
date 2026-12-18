import { expect, test } from "@playwright/test";
import { resolve } from "node:path";
import { json, text } from "node:stream/consumers";
import { pathToFileURL } from "node:url";

test.beforeEach(async ({ page }) => {
  test.skip(
    !process.env.GRAZETRACE_FIELD_SHEET,
    "Set GRAZETRACE_FIELD_SHEET to an exported station sheet",
  );
  const file = resolve(process.env.GRAZETRACE_FIELD_SHEET);
  await page.context().setOffline(true);
  await page.goto(pathToFileURL(file).href);
});

test("the station sheet links contacts offline and prints in light", async ({
  page,
}) => {
  const mapData = JSON.parse(await page.locator("#map-data").textContent());
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download project" }).click();
  const saved = await json(await (await download).createReadStream());
  const generator = await page
    .locator('meta[name="generator"]')
    .getAttribute("content");
  expect(saved.generator).toBe(generator);
  expect(saved.prediction).toEqual(mapData.event.prediction);
  const other = mapData.stations.find((s) => s.name !== mapData.active);
  if (other) {
    const directions = page.locator("#station-link");
    const active = mapData.stations.find((s) => s.name === mapData.active);
    const destination = await directions.getAttribute("href");
    expect(new URL(destination).searchParams.get("destination")).toBe(
      active.latitude + "," + active.longitude,
    );
    const osm = new URL(await page.locator("#osm-link").getAttribute("href"));
    expect(
      [osm.searchParams.get("mlat"), osm.searchParams.get("mlon")].map(Number),
    ).toEqual([active.latitude, active.longitude]);
    await page
      .locator("#map .station-pin")
      .getByText(mapData.labels[other.name], { exact: true })
      .locator("..")
      .focus();
    await page.keyboard.press("Enter");
    await expect(page.locator(".leaflet-popup-content")).toContainText(
      "Station " + other.name,
    );
    await expect(page.locator(".leaflet-popup-content")).toContainText(
      "Prediction window",
    );
    await expect(directions).toHaveAttribute("href", destination);
    await expect(page.locator("#station-heading")).toHaveText(
      "Station " + mapData.active,
    );
    await page.keyboard.press("Escape");
  }
  await expect(
    page.locator('#contacts tbody[aria-current="true"]'),
  ).toHaveAttribute("data-station", mapData.active);
  await page.locator(".contact-time").first().click();
  await expect(page.locator("#lunar-terrain .selected")).toBeVisible();
  await expect(
    page.locator('#prediction [id^="inspect-limb-"].selected'),
  ).toBeVisible();
  const control = page.getByLabel("Appearance");
  const figure = page.locator("#prediction svg");
  await control.selectOption("dark");
  await page.emulateMedia({ media: "print" });
  await expect(control).toBeHidden();
  // Verify ink and paper both survive compositing on a file:// origin.
  const samples = await page.evaluate(
    async (png) => {
      const image = new Image();
      image.src = "data:image/png;base64," + png;
      await image.decode();
      const ctx = new OffscreenCanvas(image.width, image.height).getContext(
        "2d",
      );
      ctx.drawImage(image, 0, 0);
      const pixels = ctx.getImageData(0, 0, image.width, image.height).data;
      let paper = 0,
        ink = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        const [r, g, b] = [pixels[i], pixels[i + 1], pixels[i + 2]];
        if (Math.min(r, g, b) > 200) paper++;
        if (Math.max(r, g, b) < 100) ink++;
      }
      return { paper: paper / (pixels.length / 4), ink };
    },
    (await figure.screenshot()).toString("base64"),
  );
  expect(samples.paper).toBeGreaterThan(0.5);
  expect(samples.ink).toBeGreaterThan(0);
});

test("the KML scan pairs longitude and latitude with vertex UTC", async ({
  page,
}) => {
  const mapData = JSON.parse(await page.locator("#map-data").textContent());
  const kmlDownload = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Download station array (KML)" })
    .click();
  const exported = await page.evaluate(
    (source) => {
      const doc = new DOMParser().parseFromString(source, "application/xml");
      const scan = doc
        .querySelector('Data[name="vertexUtc"]')
        ?.closest("Placemark");
      return {
        description: doc.querySelector("Document > description").textContent,
        vertices: scan
          ?.querySelector("coordinates")
          .textContent.split(" ")
          .map((p) => p.split(",").map(Number)),
        times: scan?.querySelector("Data value").textContent.split(" "),
      };
    },
    await text(await (await kmlDownload).createReadStream()),
  );
  expect(exported.description).toContain(
    mapData.event.prediction.provenance.replay_sha256,
  );
  const scan = mapData.guide.scan;
  expect(scan.points.length).toBeGreaterThan(1);
  expect(exported.vertices).toHaveLength(scan.points.length);
  expect(exported.times).toEqual(
    scan.points.map(([, , seconds]) =>
      new Date(
        Date.parse(scan.epoch) + Math.round(seconds * 1000),
      ).toISOString(),
    ),
  );
  for (const i of [0, scan.points.length - 1]) {
    const [lat, lon] = scan.points[i];
    expect(exported.vertices[i][0]).toBeCloseTo(lon, 6);
    expect(exported.vertices[i][1]).toBeCloseTo(lat, 6);
  }
});
