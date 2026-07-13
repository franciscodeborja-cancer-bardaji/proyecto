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

  const severityRank = {
    "critica": 4,
    "critico": 4,
    "alta": 3,
    "aviso": 2,
    "media": 2,
    "informativa": 1,
    "baja": 1,
    "sin clasificar": 0,
  };

  const normalizeText = (value) =>
    value
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");

  const parseDate = (value) => {
    const match = value.match(/(\d{1,2})\/(\d{1,2})\/(\d{4})\s+(\d{1,2}):(\d{2})/);
    if (!match) {
      return null;
    }
    const [, day, month, year, hour, minute] = match;
    return new Date(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute)).getTime();
  };

  const parseNumber = (value) => {
    const normalized = value.replace(/\s/g, "").replace(",", ".");
    return /^-?\d+(\.\d+)?$/.test(normalized) ? Number(normalized) : null;
  };

  const getSortValue = (cell) => {
    const raw = cell.dataset.sort || cell.textContent || "";
    const value = raw.trim();
    const normalized = normalizeText(value);

    if (Object.prototype.hasOwnProperty.call(severityRank, normalized)) {
      return { type: "number", value: severityRank[normalized] };
    }

    const dateValue = parseDate(value);
    if (dateValue !== null) {
      return { type: "number", value: dateValue };
    }

    const numberValue = parseNumber(value);
    if (numberValue !== null) {
      return { type: "number", value: numberValue };
    }

    return { type: "text", value: normalized };
  };

  document.querySelectorAll("table").forEach((table) => {
    const headers = Array.from(table.querySelectorAll("thead th"));
    const tbody = table.tBodies[0];
    if (!headers.length || !tbody) {
      return;
    }

    headers.forEach((header, index) => {
      header.classList.add("sortable-header");
      header.tabIndex = 0;
      header.setAttribute("role", "button");
      header.setAttribute("aria-sort", "none");

      const sortTable = () => {
        const currentDirection = header.dataset.sortDirection;
        const nextDirection = currentDirection === "asc" ? "desc" : "asc";
        const rows = Array.from(tbody.querySelectorAll("tr")).filter((row) => row.cells.length === headers.length);

        headers.forEach((otherHeader) => {
          otherHeader.classList.remove("sort-asc", "sort-desc");
          otherHeader.dataset.sortDirection = "";
          otherHeader.setAttribute("aria-sort", "none");
        });

        header.dataset.sortDirection = nextDirection;
        header.classList.add(nextDirection === "asc" ? "sort-asc" : "sort-desc");
        header.setAttribute("aria-sort", nextDirection === "asc" ? "ascending" : "descending");

        rows
          .map((row, originalIndex) => ({ row, originalIndex, sortValue: getSortValue(row.cells[index]) }))
          .sort((left, right) => {
            const direction = nextDirection === "asc" ? 1 : -1;
            const leftValue = left.sortValue.value;
            const rightValue = right.sortValue.value;
            let result = 0;

            if (left.sortValue.type === "number" && right.sortValue.type === "number") {
              result = leftValue - rightValue;
            } else {
              result = String(leftValue).localeCompare(String(rightValue), "es", {
                numeric: true,
                sensitivity: "base",
              });
            }

            return result === 0 ? left.originalIndex - right.originalIndex : result * direction;
          })
          .forEach(({ row }) => tbody.appendChild(row));
      };

      header.addEventListener("click", sortTable);
      header.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          sortTable();
        }
      });
    });
  });
});
