/* global map */
import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { test, expect } from "@playwright/test";

test("magnitude changes preserve the map and a qualifying scout selection", async ({
  page,
}, info) => {
  const file = info.outputPath("calendar.html");
  execFileSync("python", [
    "-c",
    `
import sys
from pathlib import Path
from grazetrace.templating import render_page
from grazetrace.survey import MAP_ROW_SCALE, encode_map_rows
star = {"identifiers":["XZ 1"], "source":"XZ80Q 1", "magnitude":4}
survey = {"title":"Test calendar", "start":"2027-01-01", "end":"2027-03-01", "bbox":[0,0,2,2],
          "faintest":6.5, "eop_end":"2027-12-01", "catalogue_sha256":"test", "row_scale":MAP_ROW_SCALE.tolist(), "stars":{"1":star}}
track = {"star":"1", "limit":"N", "deltas":encode_map_rows([[0,0,1798800000,5,8,-20,50,0,5.25],[1,1,1798800060,30,-15,30,50,3,29.75]])}
Path(sys.argv[1]).write_text(render_page("survey.html", standalone=True, survey=survey, paths=[track]), encoding="utf-8")
`,
    file,
  ]);
  await page.context().setOffline(true);
  await page.goto(pathToFileURL(file).href);
  const pan = (lat, lon) =>
    page.evaluate(
      ([lat, lon]) => {
        // The test drives Leaflet's normal moveend event.
        map.setView([lat, lon], 14, { animate: false });
      },
      [lat, lon],
    );
  await pan(1.001, 1.001);
  await expect(page.locator("tbody tr td").first()).toHaveText(
    "2027-01-01 10:41",
  );
  await page.getByRole("button", { name: "XZ 1" }).click();
  await expect(page.locator("tbody tr td").nth(4)).toHaveText("3.0′");
  await expect(page.locator("tbody tr td").nth(5)).toHaveText("-15°");
  await expect(page.locator("tbody tr td").nth(6)).toHaveText("30°");
  const mag = page.getByLabel("Faintest magnitude");
  await mag.focus();
  const mapElement = page.locator("#map");
  const rect = await mapElement.boundingBox();
  const scout = page.getByRole("link", { name: "Download event for Scout" });
  const event = await scout.getAttribute("href");
  const picked = JSON.parse(decodeURIComponent(event.split(",")[1]));
  expect(picked.generator).toBe(
    await page.locator('meta[name="generator"]').getAttribute("content"),
  );
  expect(await page.locator("#leaflet-license").textContent()).toContain(
    "Volodymyr Agafonkin",
  );
  expect(picked.reference).toEqual({ latitude: 1, longitude: 1, height: 0 });
  expect(picked.epoch).toBe("2027-01-01T10:41:00.000Z");
  await pan(1.001, 361.001);
  await expect(scout).toHaveAttribute("href", event);
  await expect(scout).toBeVisible();
  expect(await page.evaluate(() => map.getCenter().lng)).toBeCloseTo(1.001);
  await mag.fill("5");
  await expect(scout).toHaveAttribute("href", event);
  await expect(scout).toBeVisible();
  await mag.fill("3");
  await expect(scout).toBeHidden();
  expect(await mapElement.boundingBox()).toEqual(rect);
  await mag.fill("5");
  await pan(0.5, 0.5);
  const count = page.locator("#count");
  await expect(count).toContainText("0 tracks in view");
  const sun = page.getByLabel("Max. Sun altitude");
  await sun.fill("0");
  await sun.press("Tab");
  await expect(count).toContainText("1 track in view");
  const glare = page.getByLabel("Lunar glare");
  await glare.selectOption("bright");
  await expect(count).toContainText("0 tracks in view");
  await glare.selectOption("3");
  await expect(count).toContainText("0 tracks in view");
  await glare.selectOption("1");
  await expect(count).toContainText("1 track in view");
  const altitude = page.getByLabel("Min. star altitude");
  await altitude.fill("25");
  await altitude.press("Tab");
  await expect(count).toContainText("0 tracks in view");
  await altitude.fill("");
  await altitude.press("Tab");
  await pan(0.5, 1);
  await expect(count).toContainText("0 tracks in view");
});
