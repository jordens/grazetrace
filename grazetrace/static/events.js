const picker = document.querySelector("#event-file");
const progress = document.querySelector(".progress");
for (const link of document.querySelectorAll("a[data-progress]"))
  link.addEventListener("click", (e) => {
    if (
      !e.defaultPrevented &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.shiftKey &&
      !e.altKey
    )
      progress.textContent = link.dataset.progress;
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
