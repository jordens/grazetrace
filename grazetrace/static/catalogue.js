/* exported lookupGaia */

async function lookupGaia(id) {
  const response = await fetch("/plan?star", {
    method: "POST",
    body: new URLSearchParams({ id }),
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
