const stars = JSON.parse(document.querySelector("#stars").textContent);
const resolved = new Map(Object.entries(stars));
const field = (id) => document.getElementById(id);
for (const name of Object.keys(stars)) field("known").append(new Option(name));
const form = document.querySelector("form"),
  status = document.querySelector("output");
form.onsubmit = async (e) => {
  e.preventDefault();
  const save = e.submitter?.value === "save";
  const target = field("target").value.trim();
  try {
    form.inert = true;
    status.textContent = "Reading catalogue solution…";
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
      await saveProject(project, status, e.submitter);
      form.inert = false;
    } else {
      form.elements.plan.value = JSON.stringify(project);
      status.textContent = "Preparing the scout…";
      form.submit();
    }
  } catch (error) {
    form.inert = false;
    status.textContent = error.message;
  }
};
window.addEventListener("pageshow", () => {
  form.inert = false;
  status.textContent = "";
});
