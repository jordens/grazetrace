(() => {
  const control = document.querySelector(".appearance select");
  const system = matchMedia("(prefers-color-scheme: dark)");
  const key = "grazetrace-appearance";
  try {
    const saved = localStorage.getItem(key);
    if (saved === "light" || saved === "dark") control.value = saved;
  } catch {
    /* Offline files may have no browser storage. */
  }
  function apply() {
    document.documentElement.dataset.palette =
      control.value === "system"
        ? system.matches
          ? "dark"
          : "light"
        : control.value;
  }
  control.onchange = () => {
    apply();
    try {
      localStorage.setItem(key, control.value);
    } catch {
      /* Applies to this sheet. */
    }
  };
  system.addEventListener("change", apply);
  apply();
})();
