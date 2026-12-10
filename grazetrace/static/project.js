/* exported fileSlug, downloadFile, downloadProject */

function fileSlug(text) {
  return text
    .normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-")
    .slice(0, 60)
    .replace(/^-+|-+$/g, "");
}
function downloadFile(blob, filename) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

function downloadProject(project) {
  const target = fileSlug(project.title.split(" · ")[0]) || "graze";
  const documentData = {
    ...project,
    generator: document.querySelector('meta[name="generator"]').content,
  };
  const file = new Blob([JSON.stringify(documentData, null, 2) + "\n"], {
    type: "application/json",
  });
  downloadFile(
    file,
    project.epoch.slice(0, 10) + "_" + target + ".project.json",
  );
}
