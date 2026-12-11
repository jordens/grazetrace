/* global lookupGaia, targetLookup, saveProject, trackProject, projectChanged */

const stars = JSON.parse(document.querySelector("#stars").textContent);
const resolved = new Map(Object.entries(stars));
const field = (id) => document.getElementById(id);
for (const name of Object.keys(stars)) field("known").append(new Option(name));
const form = document.querySelector("form"),
  statusOutput = document.querySelector("output");
const inputs = [...form.querySelectorAll("input:not([type=hidden])")];
trackProject(
  () => inputs.map((input) => input.value),
  inputs.map((input) => input.defaultValue),
);
form.oninput = projectChanged;
field("target").oninput = () => targetLookup(field("target").value.trim());
form.onsubmit = async (e) => {
  e.preventDefault();
  const save = e.submitter?.value === "save";
  const target = field("target").value.trim();
  try {
    form.inert = true;
    statusOutput.textContent = "Reading catalogue solution…";
    const star = resolved.get(target) ?? (await lookupGaia(target));
    resolved.set(target, star);
    const project = {
      title: Object.hasOwn(stars, target)
        ? target.split(" · ")[0]
        : star.source,
      epoch: new Date(field("epoch").value + "Z").toISOString(),
      star,
      reference: {
        latitude: field("lat").valueAsNumber,
        longitude: field("lon").valueAsNumber,
        height: field("height").valueAsNumber,
      },
    };
    if (save) {
      await saveProject(project, statusOutput, e.submitter);
      form.inert = false;
    } else {
      form.elements.plan.value = JSON.stringify(project);
      statusOutput.textContent = "Preparing the scout…";
      form.submit();
    }
  } catch (error) {
    form.inert = false;
    statusOutput.textContent = error.message;
  }
};
window.addEventListener("pageshow", () => {
  form.inert = false;
  statusOutput.textContent = "";
});
