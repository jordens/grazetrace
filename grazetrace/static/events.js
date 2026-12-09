const picker = document.querySelector("#event-file");
const progress = document.querySelector(".progress");
document
  .querySelector("[data-edit-example]")
  ?.addEventListener("click", (e) => {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey)
      progress.textContent =
        "Preparing station predictions. The first terrain download can take several minutes.";
  });
picker?.addEventListener("change", () => {
  if (!picker.files.length) return;
  picker.form.inert = true;
  progress.textContent = "Opening file and preparing the planner…";
  picker.form.requestSubmit();
});
window.addEventListener("pageshow", () => {
  if (picker) {
    picker.form.inert = false;
    picker.value = "";
  }
  progress.textContent = "";
});
