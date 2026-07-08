document.addEventListener("DOMContentLoaded", () => {
  const triggerList = document.querySelectorAll('[data-bs-toggle="tab"]');
  triggerList.forEach((trigger) => {
    trigger.addEventListener("shown.bs.tab", (event) => {
      const target = event.target.getAttribute("data-bs-target");
      if (target) {
        history.replaceState(null, "", `${location.pathname}${target}`);
      }
    });
  });

  if (location.hash) {
    const tab = document.querySelector(`[data-bs-target="${location.hash}"]`);
    if (tab && window.bootstrap) {
      window.bootstrap.Tab.getOrCreateInstance(tab).show();
    }
  }
});

