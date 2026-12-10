const report = document.getElementById("report");
report.addEventListener("click", (event) => {
  const button = event.target.closest("tr")?.querySelector(".contact-time");
  if (!button || button.disabled) return;
  const select = button.getAttribute("aria-pressed") !== "true";
  const readout = document.getElementById("crest-coordinate");
  if (readout)
    readout.textContent = select
      ? document.getElementById("inspect-terrain-" + button.dataset.contact)
          ?.dataset.label || ""
      : "";
  report
    .querySelector('.contact-time[aria-pressed="true"]')
    ?.setAttribute("aria-pressed", "false");
  report
    .querySelectorAll('[id^="inspect-"].selected')
    .forEach((mark) => mark.classList.remove("selected"));
  if (select) {
    button.setAttribute("aria-pressed", "true");
    for (const panel of ["synoptic", "limb", "timeline", "terrain"])
      document
        .getElementById("inspect-" + panel + "-" + button.dataset.contact)
        ?.classList.add("selected");
  }
});
