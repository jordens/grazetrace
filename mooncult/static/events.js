const form = document.querySelector("form[data-open-plan]");
const picker = form.querySelector('input[type="file"]');
const progress = document.querySelector(".progress");
document
  .querySelector("[data-edit-example]")
  ?.addEventListener("click", (e) => {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey)
      progress.textContent =
        "Preparing station predictions. The first terrain download can take several minutes.";
  });
picker.onchange = async () => {
  const file = picker.files[0];
  if (!file) return;
  form.inert = true;
  progress.textContent = "Reading file…";
  try {
    const content = await file.text();
    form.elements.filename.value = file.name;
    if (/^Grazing Occultations?\b/i.test(content.trimStart())) {
      form.action = "/plan?path";
      form.enctype = "multipart/form-data";
      picker.name = "path_file";
      form.submit();
      return;
    }
    const input = JSON.parse(content);
    let event = input.inputs?.event ?? input;
    if (input.inputs && input.stations)
      event = stationProject(
        { ...event, timeline_epoch: input.epoch },
        input.stations,
        input.active_station,
      );
    progress.textContent = event.stations
      ? "Calculating station predictions…"
      : "Preparing the scouting map…";
    form.elements.plan.value = JSON.stringify(event);
    // Let the browser paint the status before starting the document navigation.
    if (!document.hidden)
      await new Promise((resolve) =>
        requestAnimationFrame(() => setTimeout(resolve, 0)),
      );
    form.submit();
  } catch {
    form.inert = false;
    picker.value = "";
    progress.textContent =
      "Could not read the selected file. Check its format.";
  }
};
window.addEventListener("pageshow", () => {
  form.inert = false;
  form.action = "/plan";
  picker.removeAttribute("name");
  form.removeAttribute("enctype");
  form.elements.filename.value = "";
  picker.value = "";
  progress.textContent = "";
});
