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

report.addEventListener("click", (event) => {
  const button = event.target.closest("tr")?.querySelector(".contact-time");
  if (!button || button.disabled) return;
  const select = button.getAttribute("aria-pressed") !== "true";
  report
    .querySelector('.contact-time[aria-pressed="true"]')
    ?.setAttribute("aria-pressed", "false");
  report
    .querySelectorAll('[id^="inspect-"].selected')
    .forEach((mark) => mark.classList.remove("selected"));
  if (select) {
    button.setAttribute("aria-pressed", "true");
    for (const panel of ["synoptic", "limb", "timeline"])
      document
        .getElementById("inspect-" + panel + "-" + button.dataset.contact)
        ?.classList.add("selected");
  }
  highlightTerrainContact();
});
