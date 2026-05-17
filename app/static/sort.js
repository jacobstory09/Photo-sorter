(function () {
  const $ = (id) => document.getElementById(id);
  const listingGrid = $("listing-grid");
  const otherGrid = $("other-grid");

  function reclassify(photoId, folder) {
    return fetch("/reclassify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_id: photoId, folder }),
    });
  }

  function postOrder(order) {
    return fetch("/order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order }),
    });
  }

  function refreshListingScreen() {
    fetch("/listing")
      .then((r) => r.json())
      .then((data) => renderListingScreen(data))
      .catch(() => {});
  }

  function handleDropFromOther(e, photoId) {
    const listingItems = Array.from(listingGrid.querySelectorAll(".listing-item"));
    const targetItem = e.target.closest(".listing-item");
    const dropIndex = targetItem ? listingItems.indexOf(targetItem) : listingItems.length;
    const currentIds = listingItems.map((el) => el.dataset.id);
    const newOrder = [...currentIds.slice(0, dropIndex), photoId, ...currentIds.slice(dropIndex)];
    reclassify(photoId, "listing")
      .then((r) => (r.ok ? postOrder(newOrder) : Promise.reject()))
      .then(() => refreshListingScreen())
      .catch(() => {});
  }

  function renderListingScreen(data) {
    if (!listingGrid || !otherGrid) return;
    const listingPhotos = data.listing || [];
    const otherPhotos = data.other || [];
    listingGrid.innerHTML = "";
    otherGrid.innerHTML = "";
    listingPhotos.forEach((p, i) => {
      const div = document.createElement("div");
      div.className = "listing-item";
      div.dataset.id = p.id;
      div.draggable = true;
      const img = document.createElement("img");
      img.src = `/photo/${p.id}`;
      img.alt = p.filename;
      img.loading = "lazy";
      const badge = document.createElement("span");
      badge.className = "order-badge";
      badge.textContent = i + 1;
      div.appendChild(img);
      div.appendChild(badge);
      listingGrid.appendChild(div);
    });
    otherPhotos.forEach((p) => {
      const div = document.createElement("div");
      div.className = "other-item";
      div.dataset.id = p.id;
      div.draggable = true;
      const img = document.createElement("img");
      img.src = `/photo/${p.id}`;
      img.alt = p.filename;
      img.loading = "lazy";
      div.appendChild(img);
      otherGrid.appendChild(div);
    });
    setupListingDragSort();
    setupOtherDropZone();
  }

  function setupListingDragSort() {
    const items = listingGrid.querySelectorAll(".listing-item");
    let dragged = null;
    items.forEach((el) => {
      el.addEventListener("dragstart", (e) => {
        dragged = el;
        el.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", el.dataset.id);
        e.dataTransfer.setData("from-listing", "1");
      });
      el.addEventListener("dragend", () => {
        el.classList.remove("dragging");
        dragged = null;
        otherGrid.classList.remove("drag-over");
      });
      el.addEventListener("dragover", (e) => {
        e.preventDefault();
        if (e.dataTransfer.types.includes("from-other")) {
          e.dataTransfer.dropEffect = "move";
          return;
        }
        if (!dragged || dragged === el) return;
        const rect = el.getBoundingClientRect();
        const mid = rect.left + rect.width / 2;
        if (e.clientX < mid) listingGrid.insertBefore(dragged, el);
        else listingGrid.insertBefore(dragged, el.nextSibling);
      });
      el.addEventListener("drop", (e) => {
        e.preventDefault();
        const photoId = e.dataTransfer.getData("text/plain");
        if (e.dataTransfer.types.includes("from-other") && photoId) {
          handleDropFromOther(e, photoId);
        }
      });
    });
    listingGrid.addEventListener("dragover", (e) => {
      if (e.dataTransfer.types.includes("from-other")) {
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
      }
    });
    listingGrid.addEventListener("drop", (e) => {
      e.preventDefault();
      const photoId = e.dataTransfer.getData("text/plain");
      if (e.dataTransfer.types.includes("from-other") && photoId) {
        handleDropFromOther(e, photoId);
      }
    });
  }

  function setupOtherDropZone() {
    otherGrid.addEventListener("dragstart", (e) => {
      const item = e.target.closest(".other-item");
      if (item) {
        e.dataTransfer.setData("text/plain", item.dataset.id);
        e.dataTransfer.setData("from-other", "1");
        e.dataTransfer.effectAllowed = "move";
        item.classList.add("dragging");
      }
    });
    otherGrid.addEventListener("dragend", () => {
      otherGrid.querySelectorAll(".other-item").forEach((el) => el.classList.remove("dragging"));
      otherGrid.classList.remove("drag-over");
    });
    otherGrid.addEventListener("dragover", (e) => {
      e.preventDefault();
      if (e.dataTransfer.types.includes("from-listing")) {
        e.dataTransfer.dropEffect = "move";
        otherGrid.classList.add("drag-over");
      }
    });
    otherGrid.addEventListener("dragleave", (e) => {
      if (!otherGrid.contains(e.relatedTarget)) otherGrid.classList.remove("drag-over");
    });
    otherGrid.addEventListener("drop", (e) => {
      e.preventDefault();
      otherGrid.classList.remove("drag-over");
      const photoId = e.dataTransfer.getData("text/plain");
      if (e.dataTransfer.types.includes("from-listing") && photoId) {
        reclassify(photoId, "other")
          .then((r) => r.ok && refreshListingScreen());
      }
    });
  }

  function saveOrder() {
    const order = Array.from(listingGrid.querySelectorAll(".listing-item")).map((el) => el.dataset.id);
    fetch("/order", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order }),
    }).catch(() => {});
  }

  function updateListingBadges() {
    listingGrid.querySelectorAll(".listing-item").forEach((el, i) => {
      const badge = el.querySelector(".order-badge");
      if (badge) badge.textContent = i + 1;
    });
  }

  listingGrid.addEventListener("dragend", () => {
    updateListingBadges();
    saveOrder();
  });

  // Load listing data when page opens (after upload flow)
  fetch("/listing")
    .then((r) => r.json())
    .then((data) => renderListingScreen(data))
    .catch(() => {});
})();
