/* exported lookupGaia, targetLookup */
function targetLookup(name) {
  const link = document.querySelector("#target-lookup");
  link.href = name
    ? "https://simbad.cfa.harvard.edu/simbad/sim-id?Ident=" +
      encodeURIComponent(name)
    : "https://simbad.cfa.harvard.edu/simbad/sim-fid";
}

async function lookupGaia(id) {
  const response = await fetch("/plan?star", {
    method: "POST",
    body: new URLSearchParams({ id }),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
