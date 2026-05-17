(function () {
  const SWIPE_THRESHOLD = 80;
  let photos = [];
  let currentIndex = -1;
  let classifications = {};
  let touchStartX = 0;
  let mouseStartX = null;

  const $ = (id) => document.getElementById(id);
  const uploadScreen = $("upload-screen");
  const swipeScreen = $("swipe-screen");
  const doneScreen = $("done-screen");
  const listingScreen = $("listing-screen");
  const uploadZone = $("upload-zone");
  const fileInput = $("file-input");
  const currentPhoto = $("current-photo");
  const photoWrapper = $("photo-wrapper");
  const progressText = $("progress-text");
  const countsEl = $("counts");
  const labelLeft = document.querySelector(".swipe-label.left");
  const labelRight = document.querySelector(".swipe-label.right");
  const btnOther = $("btn-other");
  const btnListing = $("btn-listing");
  const btnFinishLater = $("btn-finish-later");
  const btnViewListing = $("btn-view-listing");
  const btnDownload = $("btn-download");
  const downloadLink = $("download-link");
  const listingGrid = $("listing-grid");
  const otherGrid = $("other-grid");

  function showScreen(screen) {
    [uploadScreen, swipeScreen, doneScreen, listingScreen].filter(Boolean).forEach((el) => el.classList.add("hidden"));
    if (screen) screen.classList.remove("hidden");
  }

  function getNextUnclassifiedIndex() {
    for (let i = 0; i < photos.length; i++) {
      if (!classifications[photos[i].id]) return i;
    }
    return -1;
  }

  function updateProgress() {
    const total = photos.length;
    const classified = Object.keys(classifications).length;
    const listing = Object.values(classifications).filter((c) => c === "listing").length;
    const other = Object.values(classifications).filter((c) => c === "other").length;
    progressText.textContent = `Photo ${classified + 1} of ${total}`;
    countsEl.textContent = `Listing: ${listing}, Other: ${other}`;
  }

  function showCurrentPhoto() {
    const idx = getNextUnclassifiedIndex();
    if (idx === -1) {
      window.location.href = "/sort";
      return;
    }
    currentIndex = idx;
    const p = photos[idx];
    currentPhoto.src = `/photo/${p.id}`;
    currentPhoto.alt = p.filename;
    updateProgress();
    showScreen(swipeScreen);
  }

  function classifyAndNext(folder) {
    const p = photos[currentIndex];
    if (!p || classifications[p.id]) return;
    fetch("/classify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ photo_id: p.id, folder }),
    })
      .then((r) => r.json())
      .then((data) => {
        classifications[p.id] = folder;
        if (data.next) {
          const nextIdx = photos.findIndex((x) => x.id === data.next.id);
          currentIndex = nextIdx >= 0 ? nextIdx : getNextUnclassifiedIndex();
          if (currentIndex >= 0) {
            const next = photos[currentIndex];
            currentPhoto.src = `/photo/${next.id}`;
            currentPhoto.alt = next.filename;
          } else {
            window.location.href = "/sort";
          }
        } else {
          window.location.href = "/sort";
        }
        updateProgress();
      })
      .catch(() => {});
  }

  // Upload
  const uploadError = $("upload-error");
  const uploadProgressWrap = $("upload-progress-wrap");
  const uploadProgress = $("upload-progress");
  const uploadProgressLabel = $("upload-progress-label");
  function showUploadError(msg) {
    uploadError.textContent = msg || "";
    uploadError.classList.toggle("hidden", !msg);
  }
  function setUploadProgress(pct) {
    const show = pct !== null && pct >= 0;
    uploadProgressWrap.classList.toggle("hidden", !show);
    if (show) {
      uploadProgress.value = pct;
      uploadProgressLabel.textContent = Math.round(pct) + "%";
    }
  }

  uploadZone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    const files = fileInput.files;
    if (!files.length) return;
    showUploadError("");
    setUploadProgress(0);
    const form = new FormData();
    for (let i = 0; i < files.length; i++) form.append("files", files[i]);
    const xhr = new XMLHttpRequest();
    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable) setUploadProgress((e.loaded / e.total) * 100);
      else setUploadProgress(50);
    });
    xhr.addEventListener("load", () => {
      setUploadProgress(null);
      const contentType = xhr.getResponseHeader("content-type") || "";
      const isJson = contentType.includes("application/json");
      let data;
      try {
        data = isJson ? JSON.parse(xhr.responseText) : { photos: [] };
      } catch {
        data = { photos: [] };
      }
      if (xhr.status !== 200) {
        showUploadError(data.error || `Upload failed (${xhr.status}).`);
        return;
      }
      photos = data.photos || [];
      classifications = {};
      if (photos.length === 0) {
        showUploadError("No photos were accepted. Use JPG, PNG, HEIC, GIF, WebP, BMP, or TIFF.");
        return;
      }
      if (data.skipped > 0) {
        showUploadError(`${photos.length} uploaded, ${data.skipped} skipped (wrong type).`);
        setTimeout(() => showUploadError(""), 4000);
      }
      showCurrentPhoto();
    });
    xhr.addEventListener("error", () => {
      setUploadProgress(null);
      showUploadError("Upload failed. Try again.");
    });
    xhr.addEventListener("abort", () => setUploadProgress(null));
    xhr.open("POST", "/upload");
    xhr.send(form);
  });

  uploadZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    uploadZone.classList.add("dragover");
  });
  uploadZone.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
  uploadZone.addEventListener("drop", (e) => {
    e.preventDefault();
    uploadZone.classList.remove("dragover");
    const files = e.dataTransfer.files;
    if (!files.length) return;
    fileInput.files = files;
    fileInput.dispatchEvent(new Event("change"));
  });

  // Swipe (touch)
  photoWrapper.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches.length !== 1) return;
      touchStartX = e.touches[0].clientX;
      labelLeft.classList.remove("highlight-left");
      labelRight.classList.remove("highlight-right");
    },
    { passive: true }
  );
  photoWrapper.addEventListener("touchmove", (e) => {
    if (e.touches.length !== 1) return;
    const x = e.touches[0].clientX;
    const delta = x - touchStartX;
    labelLeft.classList.toggle("highlight-left", delta < -30);
    labelRight.classList.toggle("highlight-right", delta > 30);
  });
  photoWrapper.addEventListener("touchend", (e) => {
    if (e.changedTouches.length !== 1) return;
    const x = e.changedTouches[0].clientX;
    const delta = x - touchStartX;
    if (delta < -SWIPE_THRESHOLD) classifyAndNext("other");
    else if (delta > SWIPE_THRESHOLD) classifyAndNext("listing");
    labelLeft.classList.remove("highlight-left");
    labelRight.classList.remove("highlight-right");
  });

  // Swipe (mouse)
  photoWrapper.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    mouseStartX = e.clientX;
    labelLeft.classList.remove("highlight-left");
    labelRight.classList.remove("highlight-right");
  });
  photoWrapper.addEventListener("mousemove", (e) => {
    if (mouseStartX === null) return;
    const delta = e.clientX - mouseStartX;
    labelLeft.classList.toggle("highlight-left", delta < -30);
    labelRight.classList.toggle("highlight-right", delta > 30);
  });
  photoWrapper.addEventListener("mouseup", (e) => {
    if (e.button !== 0) return;
    if (mouseStartX === null) return;
    const delta = e.clientX - mouseStartX;
    if (delta < -SWIPE_THRESHOLD) classifyAndNext("other");
    else if (delta > SWIPE_THRESHOLD) classifyAndNext("listing");
    mouseStartX = null;
    labelLeft.classList.remove("highlight-left");
    labelRight.classList.remove("highlight-right");
  });
  photoWrapper.addEventListener("mouseleave", () => {
    mouseStartX = null;
    labelLeft.classList.remove("highlight-left");
    labelRight.classList.remove("highlight-right");
  });

  const photoLightbox = $("photo-lightbox");
  const lightboxPhoto = $("lightbox-photo");
  const lightboxClose = $("lightbox-close");
  function openLightbox() {
    if (!currentPhoto.src) return;
    lightboxPhoto.src = currentPhoto.src;
    lightboxPhoto.alt = currentPhoto.alt;
    photoLightbox.classList.remove("hidden");
    photoLightbox.setAttribute("aria-hidden", "false");
  }
  function closeLightbox() {
    photoLightbox.classList.add("hidden");
    photoLightbox.setAttribute("aria-hidden", "true");
  }
  photoWrapper.addEventListener("click", (e) => {
    if (e.target === photoWrapper || e.target === currentPhoto) openLightbox();
  });
  photoLightbox.addEventListener("click", (e) => {
    if (e.target === photoLightbox || e.target === lightboxClose) closeLightbox();
  });
  lightboxClose.addEventListener("click", closeLightbox);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !photoLightbox.classList.contains("hidden")) {
      closeLightbox();
    }
  });

  // Buttons
  btnOther.addEventListener("click", () => classifyAndNext("other"));
  btnListing.addEventListener("click", () => classifyAndNext("listing"));
  btnFinishLater.addEventListener("click", () => {
    $("done-message").textContent = "You can view listing order or download. Unclassified photos will be in the Unclassified folder.";
    showScreen(doneScreen);
  });

  document.addEventListener("keydown", (e) => {
    if (swipeScreen.classList.contains("hidden")) return;
    if (e.target.closest("input") || e.target.closest("textarea")) return;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      if (!photoLightbox.classList.contains("hidden")) closeLightbox();
      classifyAndNext("other");
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      if (!photoLightbox.classList.contains("hidden")) closeLightbox();
      classifyAndNext("listing");
    }
  });

  btnDownload.addEventListener("click", () => {
    window.location.href = "/download";
  });

  function refreshListingScreen() {
    fetch("/listing")
      .then((r) => r.json())
      .then((data) => renderListingScreen(data))
      .catch(() => {});
  }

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
    otherGrid.addEventListener("dragend", (e) => {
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

  if (listingGrid) listingGrid.addEventListener("dragend", () => {
    updateListingBadges();
    saveOrder();
  });
})();
