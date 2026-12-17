import { expect, test } from "@playwright/test";
import { resolve } from "node:path";
import { json, text } from "node:stream/consumers";
import { pathToFileURL } from "node:url";

test("the station sheet links contacts offline and prints in light", async ({
  page,
}) => {
  test.skip(
    !process.env.GRAZETRACE_FIELD_SHEET,
    "Set GRAZETRACE_FIELD_SHEET to an exported station sheet",
  );
  const file = resolve(process.env.GRAZETRACE_FIELD_SHEET);
  await page.context().setOffline(true);
  await page.goto(pathToFileURL(file).href);
  const mapData = JSON.parse(await page.locator("#map-data").textContent());
  if (mapData.guide?.scan) {
    await expect(page.locator("#scan-key")).toContainText("occulted toward");
    await expect(page.locator("#map path.limb-scan")).toBeAttached();
  }
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download project" }).click();
  const saved = await json(await (await download).createReadStream());
  const generator = await page
    .locator('meta[name="generator"]')
    .getAttribute("content");
  expect(saved.generator).toBe(generator);
  expect(saved.prediction.provenance).toEqual(
    mapData.event.prediction.provenance,
  );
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
  expect(exported.description).toContain(generator);
  expect(exported.description).toContain(
    saved.prediction.provenance.replay_sha256,
  );
  const scan = mapData.guide?.scan;
  if (scan) {
    expect(exported.vertices).toHaveLength(scan.points.length);
    expect(exported.times).toEqual(
      scan.points.map(([, , seconds]) =>
        new Date(
          Date.parse(scan.epoch) + Math.round(seconds * 1000),
        ).toISOString(),
      ),
    );
    for (const i of [
      0,
      Math.floor(scan.points.length / 2),
      scan.points.length - 1,
    ]) {
      const [lat, lon] = scan.points[i];
      expect(exported.vertices[i]).toHaveLength(2);
      expect(exported.vertices[i][0]).toBeCloseTo(lon, 6);
      expect(exported.vertices[i][1]).toBeCloseTo(lat, 6);
    }
  }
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
  for (const site of mapData.stations) {
    const result = saved.prediction.stations[site.name];
    expect(result.dark).toEqual(site.dark);
    expect(result.fresnel_s).toEqual(site.fresnel_s);
    if (site.mapped_surface?.dataset && site.mapped_surface.source) {
      await expect(
        page.locator("footer[aria-label='Elevation data credits']"),
      ).toContainText(site.mapped_surface.dataset);
      const sample = saved.stations.find(
        (s) => s.name === site.name,
      ).mapped_surface;
      expect(sample.source ?? saved.elevation_sources[sample.dataset]).toBe(
        site.mapped_surface.source,
      );
    }
  }
  await expect(page).toHaveTitle(
    new RegExp(`Station ${mapData.active} field sheet`),
  );
  await expect(page.locator("#map .station-pin")).toHaveCount(
    mapData.stations.length,
  );
  await expect(page.locator("#coordinates tr")).toHaveCount(
    mapData.stations.length,
  );
  const groups = page.locator("#contacts tbody");
  await expect(groups).toHaveCount(mapData.stations.length);
  for (const table of ["#coordinates", "#contacts"]) {
    await expect(
      page.locator(`${table} [aria-current="true"]`),
    ).toHaveAttribute("data-station", mapData.active);
  }
  for (const [index, site] of mapData.stations.entries()) {
    const group = groups.nth(index);
    await expect(group.getByRole("rowheader")).toContainText(site.name);
    await expect(
      page.locator("#coordinates tr").nth(index).locator("td").first(),
    ).toHaveText(mapData.labels[site.name]);
    const count = 2 * site.dark.length - site.clipped.filter(Boolean).length;
    await expect(group.locator("td").filter({ hasText: /^[DR]$/ })).toHaveCount(
      count,
    );
  }
  const named = mapData.stations.filter(
    (s) => mapData.labels[s.name] !== s.name,
  );
  if (named.length) {
    await expect(
      page.getByRole("columnheader", { name: "Name", exact: true }),
    ).toBeVisible();
    const row = page
      .locator("#coordinates tr")
      .filter({ has: page.getByText(named[0].name, { exact: true }) });
    await expect(row.locator("td").first()).toHaveText(
      mapData.labels[named[0].name],
    );
  }
  await page.locator(".contact-time").first().click();
  await expect(page.locator("#lunar-terrain .selected")).toBeVisible();
  await expect(
    page.locator('#prediction [id^="inspect-limb-"].selected'),
  ).toBeVisible();
  const control = page.getByLabel("Appearance");
  const figure = page.locator("#prediction svg");
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(figure).toHaveCSS("filter", /night-figure/);
  await page.emulateMedia({ colorScheme: "light" });
  await expect(figure).toHaveCSS("filter", "none");
  await control.selectOption("dark");
  await page.reload();
  await expect(control).toHaveValue("dark");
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
      let light = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        if (Math.min(pixels[i], pixels[i + 1], pixels[i + 2]) > 200) light++;
      }
      return light / (image.width * image.height);
    },
    (await figure.screenshot()).toString("base64"),
  );
  expect(samples).toBeGreaterThan(0.001);
  expect(samples).toBeLessThan(0.2);
  await page.emulateMedia({ media: "print" });
  await expect(control).toBeHidden();
  await expect(figure).toHaveCSS("filter", "none");
  await expect(page.locator("body")).toHaveCSS(
    "background-color",
    "rgb(255, 255, 255)",
  );
});
