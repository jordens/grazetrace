/* global lookupStar, targetLookup, saveProject, trackProject, projectChanged */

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
    const utc = field("epoch").value.replace(" ", "T").replace(/Z$/, "");
    const date = new Date(utc + "Z");
    if (!Number.isFinite(date.getTime()) || !date.toISOString().startsWith(utc))
      throw new Error("Enter a valid UTC date and time as YYYY-MM-DD HH:MM.");
    if (Boolean(field("lat").value) !== Boolean(field("lon").value))
      throw new Error(
        "Enter both latitude and longitude, or leave both blank to find the graze.",
      );
    form.inert = true;
    statusOutput.textContent = "Reading catalogue solution…";
    const star = resolved.get(target) ?? (await lookupStar(target));
    resolved.set(target, star);
    const project = {
      title:
        star.identifiers?.[0] ??
        (Object.hasOwn(stars, target) ? target.split(" · ")[0] : star.source) ??
        target,
      epoch: date.toISOString(),
      star,
      reference: {
        latitude: field("lat").valueAsNumber,
        longitude: field("lon").valueAsNumber,
        height: field("height").valueAsNumber,
      },
    };
    if (!field("lat").value) {
      statusOutput.textContent = "Finding a graze near this UTC…";
      const response = await fetch("/plan?find-stretch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ star, epoch: project.epoch }),
      });
      if (!response.ok) throw new Error(await response.text());
      const stretch = await response.json();
      Object.assign(project.reference, stretch.reference);
      project.epoch = stretch.epoch;
    }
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
