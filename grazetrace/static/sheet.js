/* exported highlightTerrainContact */
const report = document.getElementById("report");
function highlightTerrainContact() {
  const index = report.querySelector('.contact-time[aria-pressed="true"]')
    ?.dataset.contact;
  const mark = document.getElementById("inspect-terrain-" + index);
  mark?.classList.add("selected");
  const readout = document.getElementById("crest-coordinate");
  if (readout) readout.textContent = mark?.dataset.label || "";
}
function highlightChartContact() {
  const index = report.querySelector('.contact-time[aria-pressed="true"]')
    ?.dataset.contact;
  for (const mark of report.querySelectorAll("#station-limb .selected"))
    mark.classList.remove("selected");
  if (index !== undefined)
    for (const panel of ["synoptic", "limb", "timeline"])
      document
        .getElementById("inspect-" + panel + "-" + index)
        ?.classList.add("selected");
}

async function switchChartExtent(extent) {
  const chart = document.getElementById("station-limb");
  const template = document.getElementById("alternate-extent");
  const alternate = template.content;
  if (!alternate.firstElementChild) {
    extent.disabled = true;
    try {
      const bytes = Uint8Array.from(atob(alternate.textContent), (c) =>
        c.charCodeAt(0),
      );
      const stream = new Blob([bytes])
        .stream()
        .pipeThrough(new DecompressionStream("gzip"));
      template.innerHTML = await new Response(stream).text();
    } finally {
      extent.disabled = false;
    }
    if (!extent.isConnected) return;
  }
  const previous = chart.firstElementChild;
  chart.replaceChildren(alternate.firstElementChild);
  alternate.replaceChildren(previous);
  extent.setAttribute(
    "aria-pressed",
    String(extent.getAttribute("aria-pressed") !== "true"),
  );
  highlightChartContact();
}

report.addEventListener("click", (event) => {
  const extent = event.target.closest("#chart-extent");
  if (extent) return switchChartExtent(extent);
  const button = event.target.closest("tr")?.querySelector(".contact-time");
  if (!button || button.disabled) return;
  const select = button.getAttribute("aria-pressed") !== "true";
  report
    .querySelector('.contact-time[aria-pressed="true"]')
    ?.setAttribute("aria-pressed", "false");
  report
    .querySelectorAll('[id^="inspect-"].selected')
    .forEach((mark) => mark.classList.remove("selected"));
  if (select) button.setAttribute("aria-pressed", "true");
  highlightChartContact();
  highlightTerrainContact();
});
