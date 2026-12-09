/* global downloadProject */
/* exported saveProject, projectStatus */

const storageMeta = document.querySelector('meta[name="desktop-project"]');
let projectBinding = storageMeta ? JSON.parse(storageMeta.content) : null;
const saveControl = document.querySelector(
  '#save-plan, #save-project, button[value="save"]',
);
const projectLabel = document.createElement("small");
let editRevision = 0;
let recoveryButton;
let unsaved = false;
function warnBeforeLeaving(e) {
  e.preventDefault();
  e.returnValue = true;
}
function projectStatus(edited) {
  if (edited) {
    editRevision++;
    recoveryButton?.remove();
  }
  if (!storageMeta || !saveControl) return;
  unsaved = Boolean(edited);
  if (unsaved) window.addEventListener("beforeunload", warnBeforeLeaving);
  else window.removeEventListener("beforeunload", warnBeforeLeaving);
  const name = storageMeta.dataset.name || "New project";
  projectLabel.textContent = " " + name + (edited ? " · Unsaved changes" : "");
  projectLabel.title =
    storageMeta.dataset.name || !storageMeta.hasAttribute("data-native")
      ? storageMeta.dataset.destination
      : "Choose a location on first save";
  saveControl.after(projectLabel);
}
projectStatus(storageMeta?.hasAttribute("data-edited"));
document.addEventListener("input", (e) => {
  if (e.target.closest("form")) projectStatus(true);
});
document.addEventListener("formdata", (e) => {
  if (!e.target.elements.plan || e.target.target === "_blank") return;
  if (projectBinding?.key)
    e.formData.set("desktop", JSON.stringify(projectBinding));
  if (unsaved) {
    // The next planner page receives the edited project in this form.
    e.formData.set("edited", "1");
    window.removeEventListener("beforeunload", warnBeforeLeaving);
  }
});
window.addEventListener("pageshow", () => {
  if (unsaved) window.addEventListener("beforeunload", warnBeforeLeaving);
});

async function saveProject(project, status, button, saveAs = false) {
  const revision = editRevision;
  if (!projectBinding) {
    downloadProject(project);
    status.textContent = "Project downloaded.";
    return;
  }
  button.disabled = true;
  status.textContent = "Saving…";
  try {
    const response = await fetch("/save-project", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        event: project,
        binding: projectBinding,
        save_as: saveAs,
      }),
    });
    if (response.status === 204) {
      status.textContent = "Save cancelled.";
      return;
    }
    if (!response.ok) throw new Error(await response.text());
    const { key, version, path } = await response.json();
    projectBinding = { key, version };
    storageMeta.dataset.name = path.split(/[\\/]/).pop();
    storageMeta.dataset.destination = path;
    if (editRevision === revision) projectStatus(false);
    history.replaceState(null, "", "/projects/" + key);
    status.textContent = "Saved " + path;
  } catch (error) {
    status.textContent = "Could not save. " + error.message + " ";
    if (editRevision !== revision) return;
    const copy = document.createElement("button");
    copy.type = "button";
    if (storageMeta.hasAttribute("data-native")) {
      copy.textContent = "Save as…";
      copy.onclick = () => saveProject(project, status, button, true);
    } else {
      copy.textContent = "Download a copy";
      copy.onclick = () => downloadProject(project);
    }
    status.append(copy);
    recoveryButton = copy;
  } finally {
    button.disabled = false;
  }
}
