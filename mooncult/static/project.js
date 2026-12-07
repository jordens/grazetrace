function stationProject(event, stations, active) {
  const sites = stations.map(
    ({ name, latitude, longitude, height, height_source, mapped_surface }) => ({
      name,
      latitude,
      longitude,
      height,
      height_source,
      mapped_surface,
    }),
  );
  return { ...event, stations: sites, active_station: active ?? undefined };
}

function downloadProject(project) {
  const slug = project.title
    .split(" · ")[0]
    .normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-")
    .slice(0, 60)
    .replace(/^-+|-+$/g, "");
  const file = new Blob([JSON.stringify(project, null, 2) + "\n"], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download =
    project.epoch.slice(0, 10) + "_" + (slug || "graze") + ".project.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
