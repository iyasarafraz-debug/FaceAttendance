const state = { stream: null, scanTimer: null, busy: false, allRecords: false, data: null };
const video = document.querySelector("#camera-video");
const cameraFrame = document.querySelector("#camera-frame");
const cameraButton = document.querySelector("#camera-button");
const cameraStatus = document.querySelector("#camera-status");
const cameraHelp = document.querySelector("#camera-help");
const resultBox = document.querySelector("#recognition-result");

function getTeacherPin() {
  let pin = sessionStorage.getItem("teacherPin");
  if (!pin) {
    pin = window.prompt("Enter the teacher PIN to view attendance:");
    if (pin === null || !pin.trim()) return null;
    sessionStorage.setItem("teacherPin", pin);
  }
  return pin;
}

async function teacherFetch(url, options = {}) {
  const pin = getTeacherPin();
  if (!pin) throw new Error("A teacher PIN is required to view or manage attendance.");
  const headers = new Headers(options.headers || {});
  headers.set("X-Teacher-Pin", pin);
  const response = await fetch(url, { ...options, headers });
  if (response.status === 403) sessionStorage.removeItem("teacherPin");
  return response;
}

function formatToday() {
  return new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" }).format(new Date());
}

function initials(name) {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0] || "").join("");
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function renderRows() {
  if (!state.data) return;
  const search = document.querySelector("#student-search").value.trim().toLowerCase();
  const rows = (state.allRecords
    ? state.data.allRecords.map((record) => ({ name: record.name, record, date: record.date }))
    : state.data.roster.map((name) => ({
      name,
      record: state.data.records.find((item) => item.name.toLowerCase() === name.toLowerCase()),
    })))
    .filter((row) => row.name.toLowerCase().includes(search))
    .sort((a, b) => a.name.localeCompare(b.name) || (a.date || "").localeCompare(b.date || ""));

  const body = document.querySelector("#attendance-rows");
  if (rows.length === 0) {
    body.innerHTML = `<tr><td class="empty-state" colspan="3">${search ? "No students match your search." : "No attendance records to show yet."}</td></tr>`;
  } else {
    body.innerHTML = rows.map(({ name, record }) => `
      <tr>
        <td><div class="student-cell"><span class="student-avatar">${escapeHtml(initials(name))}</span>${escapeHtml(name)}</div></td>
        <td>${record ? '<span class="status-badge">Present</span>' : '<span class="status-muted">Not checked in</span>'}</td>
        <td>${record ? escapeHtml(state.allRecords ? `${record.date} · ${record.time}` : record.time) : "—"}</td>
      </tr>`).join("");
  }
  document.querySelector("#table-count").textContent = `${rows.length} ${rows.length === 1 ? "student" : "students"}`;
  document.querySelector("#show-all-button").innerHTML = state.allRecords ? "Show today <span>→</span>" : "View all records <span>→</span>";
}

async function loadOverview() {
  const [overviewResponse, recordsResponse] = await Promise.all([
    teacherFetch("/api/overview"),
    teacherFetch("/api/attendance?date=all"),
  ]);
  if (!overviewResponse.ok || !recordsResponse.ok) {
    const failedResponse = !overviewResponse.ok ? overviewResponse : recordsResponse;
    let message = "Could not load attendance data.";
    try {
      message = (await failedResponse.json()).error || message;
    } catch (error) {
      console.error("Could not read the attendance error response.", error);
    }
    throw new Error(message);
  }
  state.data = await overviewResponse.json();
  state.data.allRecords = (await recordsResponse.json()).records;
  const present = state.data.present;
  const total = state.data.total;
  document.querySelector("#present-count").textContent = present;
  document.querySelector("#roster-count").textContent = total;
  document.querySelector("#attendance-rate").textContent = total ? Math.round((present / total) * 100) : 0;
  document.querySelector("#present-caption").textContent = `${present} of ${total} students checked in`;
  document.querySelector("#attendance-date").textContent = formatToday();
  document.querySelector("#header-date").textContent = formatToday();
  renderRows();
}

function showLoadError(error) {
  document.querySelector("#attendance-rows").innerHTML = `<tr><td class="empty-state" colspan="3">${escapeHtml(error.message)} Refresh to try again.</td></tr>`;
  document.querySelector("#present-caption").textContent = "Could not load attendance";
}

function setResult(message, isError = false) {
  resultBox.textContent = message;
  resultBox.classList.toggle("error", isError);
  resultBox.hidden = false;
}

function setTeacherNotice(message, isError = false) {
  const notice = document.querySelector("#teacher-notice");
  notice.textContent = message;
  notice.classList.toggle("error", isError);
  notice.hidden = false;
}

function stopCamera() {
  if (state.scanTimer) window.clearInterval(state.scanTimer);
  state.scanTimer = null;
  if (state.stream) state.stream.getTracks().forEach((track) => track.stop());
  state.stream = null;
  video.srcObject = null;
  cameraFrame.classList.remove("camera-on");
  cameraStatus.innerHTML = "<i></i> CAMERA OFF";
  cameraButton.innerHTML = "<span>◉</span> Start camera";
  cameraHelp.textContent = "Camera access is only needed while checking in.";
}

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    setResult("Camera access requires a secure browser context. Open this app on localhost or HTTPS.", true);
    return;
  }
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } } });
    video.srcObject = state.stream;
    await video.play();
    cameraFrame.classList.add("camera-on");
    cameraStatus.innerHTML = "<i></i> CAMERA READY";
    cameraButton.innerHTML = "<span>■</span> Stop camera";
    cameraHelp.textContent = "Center your face in the guide. Checking automatically…";
    resultBox.hidden = true;
    state.scanTimer = window.setInterval(scanFrame, 1400);
  } catch (error) {
    const message = error.name === "NotAllowedError"
      ? "Camera permission was denied. Allow camera access in your browser settings and try again."
      : "Could not start the camera. Check that it is connected and not being used by another app.";
    setResult(message, true);
    stopCamera();
  }
}

async function scanFrame() {
  if (state.busy || !video.videoWidth || !state.stream) return;
  state.busy = true;
  cameraStatus.innerHTML = "<i></i> CHECKING…";
  try {
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const image = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
    if (!image) throw new Error("Could not capture a camera frame.");
    const formData = new FormData();
    formData.append("image", image, "check-in.jpg");
    const response = await fetch("/api/recognize", { method: "POST", body: formData });
    const result = await response.json();
    if (result.matched) {
      setResult(`${result.name} — ${result.message}`);
      stopCamera();
      await loadOverview();
    } else if (response.status === 422) {
      cameraStatus.innerHTML = "<i></i> CAMERA READY";
      cameraHelp.textContent = result.error;
    } else if (!response.ok) {
      throw new Error(result.error || "Face check-in is unavailable.");
    } else {
      cameraStatus.innerHTML = "<i></i> CAMERA READY";
      cameraHelp.textContent = result.message || "No roster match yet. Try better lighting and face the camera.";
    }
  } catch (error) {
    setResult(error.message, true);
    stopCamera();
  } finally {
    state.busy = false;
  }
}

function switchView(viewName) {
  const student = viewName === "student";
  document.querySelector("#teacher-view").classList.toggle("active", !student);
  document.querySelector("#student-view").classList.toggle("active", student);
  document.querySelector("#breadcrumb-current").textContent = student ? "Student check-in" : "Overview";
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.view === viewName));
  if (!student) stopCamera();
}

document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
document.querySelector("#refresh-button").addEventListener("click", () => loadOverview().catch(showLoadError));
document.querySelector("#student-search").addEventListener("input", renderRows);
const rosterImageInput = document.querySelector("#roster-image-input");
const rosterFolderInput = document.querySelector("#roster-folder-input");
const uploadFileSummary = document.querySelector("#upload-file-summary");
const uploadNotice = document.querySelector("#upload-notice");

function updateSelectedPhotos(files) {
  const imageFiles = files.filter((file) => /\.(jpe?g|png|bmp)$/i.test(file.name));
  const ignoredCount = files.length - imageFiles.length;
  const tooMany = imageFiles.length > 10;

  uploadFileSummary.textContent = imageFiles.length
    ? `${imageFiles.length} photo${imageFiles.length === 1 ? "" : "s"} selected${tooMany ? " · Choose no more than 10" : ""}${ignoredCount ? ` · ${ignoredCount} non-image file${ignoredCount === 1 ? "" : "s"} ignored` : ""}`
    : "Choose up to 10 photos · JPG, PNG, or BMP · 8 MB max each";
  uploadNotice.hidden = true;
  return imageFiles;
}

document.querySelector("#choose-photo-folder").addEventListener("click", () => rosterFolderInput.click());
rosterImageInput.addEventListener("change", () => {
  rosterFolderInput.value = "";
  updateSelectedPhotos([...rosterImageInput.files]);
});
rosterFolderInput.addEventListener("change", () => {
  rosterImageInput.value = "";
  updateSelectedPhotos([...rosterFolderInput.files]);
});

document.querySelector("#roster-upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const files = updateSelectedPhotos([...rosterImageInput.files, ...rosterFolderInput.files]);
  if (!files.length) {
    uploadNotice.textContent = "Choose one or more student photos first.";
    uploadNotice.classList.add("error");
    uploadNotice.hidden = false;
    return;
  }
  if (files.length > 10) {
    uploadNotice.textContent = "Upload no more than 10 photos at a time.";
    uploadNotice.classList.add("error");
    uploadNotice.hidden = false;
    return;
  }

  const button = document.querySelector("#roster-upload-button");
  button.disabled = true;
  uploadNotice.hidden = true;
  const formData = new FormData();
  files.forEach((file) => formData.append("images", file));
  try {
    const response = await teacherFetch("/api/roster/upload", {
      method: "POST",
      body: formData,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not add student photos.");
    uploadNotice.textContent = `${result.message} Names: ${result.added.join(", ")}.`;
    uploadNotice.classList.remove("error");
    uploadNotice.hidden = false;
    rosterImageInput.value = "";
    rosterFolderInput.value = "";
    uploadFileSummary.textContent = "Choose up to 10 photos · JPG, PNG, or BMP · 8 MB max each";
    await loadOverview();
  } catch (error) {
    uploadNotice.textContent = error.message;
    uploadNotice.classList.add("error");
    uploadNotice.hidden = false;
  } finally {
    button.disabled = false;
  }
});
document.querySelector("#show-all-button").addEventListener("click", () => {
  state.allRecords = !state.allRecords;
  renderRows();
});
document.querySelector("#reset-attendance-button").addEventListener("click", async (event) => {
  if (!window.confirm("Reset today’s attendance? Today’s records will be removed, but previous days will be kept.")) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const response = await teacherFetch("/api/attendance/reset", {
      method: "POST",
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not reset today’s attendance.");
    state.allRecords = false;
    await loadOverview();
    setTeacherNotice(result.message);
  } catch (error) {
    setTeacherNotice(error.message, true);
  } finally {
    button.disabled = false;
  }
});
cameraButton.addEventListener("click", () => state.stream ? stopCamera() : startCamera());
window.addEventListener("pagehide", stopCamera);
loadOverview().catch(showLoadError);
