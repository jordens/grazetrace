/* global downloadProject */
/* exported saveProject, trackProject, projectChanged */

const storageMeta = document.querySelector('meta[name="desktop-project"]');
let projectBinding = storageMeta ? JSON.parse(storageMeta.content) : null;
const saveControl = document.querySelector(
  '#save-plan, #save-project, button[value="save"]',
);
const projectLabel = document.createElement("small");
let readState;
let savedState;
let recoveryButton;
let unsaved = document.body.hasAttribute("data-edited");
function warnBeforeLeaving(e) {
  e.preventDefault();
  e.returnValue = true;
}
function trackProject(read, initial = read()) {
  readState = read;
  savedState = unsaved ? null : JSON.stringify(initial);
  projectChanged();
}
function projectChanged() {
  recoveryButton?.remove();
  unsaved = JSON.stringify(readState()) !== savedState;
  if (unsaved) window.addEventListener("beforeunload", warnBeforeLeaving);
  else window.removeEventListener("beforeunload", warnBeforeLeaving);
  const name = storageMeta ? storageMeta.dataset.name || "New project" : "";
  projectLabel.textContent = [name, unsaved && "Unsaved changes"]
    .filter(Boolean)
    .join(" · ");
  if (storageMeta)
    projectLabel.title =
      storageMeta.dataset.name || !storageMeta.hasAttribute("data-native")
        ? storageMeta.dataset.destination
        : "Choose a location on first save";
  saveControl.after(projectLabel);
}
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

function downloadSnapshot(project, state, status) {
  downloadProject(project);
  savedState = state;
  projectChanged();
  status.textContent = "Project download started.";
}

async function saveProject(project, status, button, saveAs = false) {
  const savingState = JSON.stringify(readState());
  if (!projectBinding) {
    downloadSnapshot(project, savingState, status);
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
    savedState = savingState;
    projectChanged();
    history.replaceState(null, "", "/projects/" + key);
    status.textContent = "Saved " + path;
  } catch (error) {
    status.textContent = "Could not save. " + error.message + " ";
    if (JSON.stringify(readState()) !== savingState) return;
    const copy = document.createElement("button");
    copy.type = "button";
    if (storageMeta.hasAttribute("data-native")) {
      copy.textContent = "Save as…";
      copy.onclick = () => saveProject(project, status, button, true);
    } else {
      copy.textContent = "Download a copy";
      copy.onclick = () => downloadSnapshot(project, savingState, status);
    }
    status.append(copy);
    recoveryButton = copy;
  } finally {
    button.disabled = false;
  }
}
