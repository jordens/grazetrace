/* global downloadFile, fileSlug */
const array = document.querySelector("#issued-array");
function highlightIssuedStation() {
  for (const row of document.querySelectorAll("[data-station]")) {
    if (row.dataset.station === array.elements.station.value)
      row.setAttribute("aria-current", "true");
    else row.removeAttribute("aria-current");
  }
}
array.addEventListener("change", highlightIssuedStation);
highlightIssuedStation();
document.querySelector("#download-issued").onclick = () => {
  const project = JSON.parse(array.elements.plan.value);
  downloadFile(
    new Blob([array.elements.plan.value], { type: "application/json" }),
    project.epoch.slice(0, 10) +
      "_" +
      fileSlug(project.title) +
      ".project.json",
  );
};
