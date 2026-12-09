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
track = {"star":"1", "limit":"N", "deltas":encode_map_rows([[0,0,1798800000,30,-15,-1,50],[1,1,1798800060,30,-15,-1,50]])}
Path(sys.argv[1]).write_text(render_page("survey.html", standalone=True, survey=survey, paths=[track]), encoding="utf-8")
`,
    file,
  ]);
  await page.context().setOffline(true);
  await page.goto(pathToFileURL(file).href);
  await page.getByRole("button", { name: "XZ 1" }).click();
  const mag = page.getByLabel("Faintest magnitude");
  await mag.focus();
  const map = page.locator("#map");
  const rect = await map.boundingBox();
  const scout = page.getByRole("link", { name: "Download event for Scout" });
  const event = await scout.getAttribute("href");
  const picked = JSON.parse(decodeURIComponent(event.split(",")[1]));
  expect(picked.reference).toEqual({ latitude: 1, longitude: 1, height: 0 });
  expect(picked.epoch).toBe("2027-01-01T10:41:00.000Z");
  await mag.fill("5");
  await expect(scout).toHaveAttribute("href", event);
  await expect(scout).toBeVisible();
  await mag.fill("3");
  await expect(scout).toBeHidden();
  expect(await map.boundingBox()).toEqual(rect);
  await map.click({
    position: {
      x: Math.round(rect.width / 2),
      y: Math.round(rect.height / 2) + 10,
    },
  });
  await page.getByRole("button", { name: "Show all months" }).click();
  await expect(page.locator("#count")).toContainText(
    "within 100 km · all months",
  );
});
