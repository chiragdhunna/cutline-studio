const byId = (id) => document.getElementById(id);
const video = byId("video");
const player = byId("player");
const form = byId("edit-form");
const seek = byId("seek");
const stageNames = ["scenes", "audio", "speech", "planning", "rendering"];
const stageLabels = {
  queued: "Queued",
  probe: "Reading video",
  scenes: "Detecting scenes",
  audio: "Analyzing audio",
  speech: "Transcribing",
  planning: "Planning edit",
  rendering: "Rendering",
  completed: "Complete",
  failed: "Failed",
};
const samples = {
  name: "Alpine Descent.mp4",
  url: "/static/demo/alpine-descent.mp4",
  poster: "/static/demo/shot-1.jpg",
  duration: 28,
  width: 960,
  height: 540,
  scenes: Array.from({ length: 4 }, (_, index) => ({
    id: `S00${index + 1}`,
    start: index * 7,
    end: (index + 1) * 7,
    thumbnail: `/static/demo/shot-${index + 1}.jpg`,
  })),
};
const state = {
  source: { ...samples, kind: "demo" },
  job: null,
  plan: null,
  analysis: null,
  maxUpload: 250,
  ffmpeg: true,
  busy: false,
  exported: false,
  tab: "highlights",
  revision: 0,
  playbackURL: null,
};

function element(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content != null) node.textContent = content;
  return node;
}

function stamp(seconds) {
  const total = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function icon(button, symbol) {
  button.querySelector("use").setAttribute("href", `#i-${symbol}`);
}

async function api(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail =
      typeof body.detail === "string" ? body.detail : body.detail?.[0]?.msg;
    throw new Error(detail || `Request failed (${response.status}).`);
  }
  return response.json();
}

function artifact(name) {
  return `/api/jobs/${state.job.id}/files/${name}`;
}

function showError(text = "") {
  const node = byId("error");
  node.textContent = text;
  node.hidden = !text;
}

function updateControls() {
  const working =
    state.busy || ["queued", "running"].includes(state.job?.status);
  byId("generate").disabled =
    working ||
    !state.ffmpeg ||
    (!state.source.file && state.source.kind !== "demo");
  byId("generate").querySelector("span").textContent = working
    ? "Generating edit…"
    : "Generate edit";
  byId("upload").disabled = state.busy;
  byId("load-demo").disabled = state.busy;
}

function updatePlayer() {
  const duration = Number.isFinite(video.duration)
    ? video.duration
    : state.source.duration || 0;
  byId("current-time").textContent = stamp(video.currentTime);
  byId("video-length").textContent = stamp(duration);
  seek.max = duration || 1;
  seek.value = video.currentTime;
  seek.style.setProperty(
    "--played",
    `${duration ? (video.currentTime / duration) * 100 : 0}%`,
  );
  if (!state.exported) {
    document.querySelectorAll(".scene-card").forEach((button) => {
      const active =
        video.currentTime >= Number(button.dataset.start) &&
        video.currentTime < Number(button.dataset.end);
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    });
  }
}

function showPlayback(url, poster, exported = false) {
  state.exported = exported;
  player.classList.toggle("sample", !exported && state.source.kind === "demo");
  video.setAttribute(
    "aria-label",
    exported ? "Edited video preview" : "Source video preview",
  );
  byId("preview-message").hidden = true;
  byId("big-play").hidden = false;
  byId("view-export").childNodes.forEach((child) => {
    if (child.nodeType === Node.TEXT_NODE)
      child.nodeValue = exported ? " Preview source" : " Preview edit";
  });
  video.poster = poster || "";
  if (url) video.src = url;
  else video.removeAttribute("src");
  video.load();
  updatePlayer();
}

function updateHeader() {
  byId("source-name").textContent = state.source.name;
  const { duration, width, height } = state.source;
  const metadata = [
    duration ? stamp(duration) : "",
    width ? `${width} × ${height}` : "",
    "Source footage",
  ];
  byId("source-meta").textContent = metadata.filter(Boolean).join("  ·  ");
}

function jump(seconds, exportMode = false) {
  const src = exportMode ? artifact("edit.mp4") : state.source.url;
  if (state.exported !== exportMode)
    showPlayback(src, exportMode ? "" : state.source.poster, exportMode);
  if (!src) return;
  const setTime = () => {
    video.currentTime = Math.min(seconds, video.duration || seconds);
    updatePlayer();
  };
  if (video.readyState > 0) setTime();
  else video.addEventListener("loadedmetadata", setTime, { once: true });
}

function drawTimeline() {
  const target = byId("timeline-content");
  const scenes = state.analysis?.scenes || state.source.scenes || [];
  const total = state.analysis?.media.duration || state.source.duration;
  byId("scene-count").textContent = scenes.length
    ? `${scenes.length} ${scenes.length === 1 ? "scene" : "scenes"}`
    : "Awaiting analysis";
  if (!scenes.length) {
    target.replaceChildren(
      element("p", "empty", "Generate an edit to detect scenes in this video."),
    );
    return;
  }
  const scale = element("div", "timescale");
  for (let index = 0; index <= 4; index += 1)
    scale.append(element("span", "", stamp((total * index) / 4)));
  const strip = element("div", "scene-strip");
  scenes.forEach((scene, index) => {
    const node = element("button", "scene-card");
    node.type = "button";
    node.dataset.start = scene.start;
    node.dataset.end = scene.end;
    node.setAttribute(
      "aria-label",
      `Scene ${index + 1}, ${stamp(scene.start)}`,
    );
    if (scene.thumbnail) {
      const image = element("img");
      image.src = state.analysis ? artifact(scene.thumbnail) : scene.thumbnail;
      image.alt = "";
      image.loading = index < 4 ? "eager" : "lazy";
      node.append(image);
    }
    node.append(
      element("span", "", `Scene ${String(index + 1).padStart(2, "0")}`),
    );
    node.addEventListener("click", () => jump(scene.start));
    strip.append(node);
  });
  target.replaceChildren(scale, strip);
  const values = state.analysis?.audio.waveform || state.source.waveform;
  if (values?.length) {
    const waveform = element("div", "waveform");
    waveform.setAttribute("role", "img");
    waveform.setAttribute("aria-label", "Source audio waveform");
    for (const amp of values) {
      const bar = element("i");
      bar.style.setProperty("--amplitude", Math.min(1, Math.max(0, amp)));
      waveform.append(bar);
    }
    target.append(waveform);
  }
  updatePlayer();
}

function selectSource(source) {
  if (state.playbackURL) URL.revokeObjectURL(state.playbackURL);
  state.playbackURL = source.file ? source.url : null;
  state.revision += 1;
  state.source = source;
  state.job = state.plan = state.analysis = null;
  state.tab = "highlights";
  byId("result").hidden = true;
  showError();
  showPlayback(source.url, source.poster);
  updateHeader();
  updateProgress();
  drawTimeline();
}

async function acceptFile(file) {
  if (!file || state.busy) return;
  if (!/\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(file.name)) {
    showError(
      "Choose a supported video file (MP4, MOV, M4V, WebM, MKV, or AVI).",
    );
  } else if (!file.size || file.size > state.maxUpload * 1024 ** 2) {
    showError(`Choose a non-empty video of ${state.maxUpload} MB or less.`);
  } else {
    selectSource({
      kind: "upload",
      file,
      name: file.name,
      url: URL.createObjectURL(file),
    });
  }
}

function updateProgress() {
  const { job } = state;
  const status = byId("pipeline-status");
  const progress = byId("progress");
  status.textContent = job ? stageLabels[job.stage] || job.status : "Ready";
  status.className = `pipeline-status ${job?.status || ""}`;
  progress.hidden = !job || ["completed", "failed"].includes(job.status);
  progress.value = job?.percent || 0;
  const current = stageNames.indexOf(job?.stage);
  for (const [index, stage] of [...byId("stages").children].entries()) {
    stage.classList.toggle(
      "done",
      job?.status === "completed" || (current >= 0 && index < current),
    );
    stage.classList.toggle("active", index === current);
  }
  if (job?.error) showError(job.error);
  updateControls();
}

function setTab(tab) {
  state.tab = tab;
  for (const button of document.querySelectorAll("[data-tab]")) {
    const active = button.dataset.tab === tab;
    button.setAttribute("aria-selected", String(active));
    button.tabIndex = active ? 0 : -1;
  }
  const panel = byId("evidence-content");
  panel.setAttribute("aria-labelledby", `${tab}-tab`);
  panel.replaceChildren();
  if (!state.plan || !state.analysis) return;
  if (tab === "details") {
    const details = element("dl", "details");
    const { audio, transcription_source, warnings } = state.analysis;
    const {
      planner,
      model,
      prompt_version,
      fallback_reason,
      music_name,
      music_reason,
    } = state.plan;
    const agentic = state.job.metrics?.agentic;
    const values = {
      Planner: planner === "llm" ? model : "Local evidence ranker",
      "Agentic mode": agentic?.enabled
        ? `${agentic.mode || "mvp"} (${agentic.attempts || 0} attempts)`
        : "Disabled",
      "Agentic quality":
        typeof agentic?.final_quality === "number"
          ? `${Math.round(agentic.final_quality * 100)}%`
          : undefined,
      Transcription: {
        whisper: "Whisper",
        "demo-reference": "Sample reference transcript",
        silent: "Silent source",
        unavailable: "Whisper unavailable",
      }[transcription_source],
      Music: [music_name, music_reason].filter(Boolean).join(" · "),
      "Source tempo estimate": audio.tempo_bpm
        ? `${audio.tempo_bpm} BPM`
        : "Insufficient rhythmic evidence",
      "Prompt version": prompt_version,
      "Local planner reason": fallback_reason?.replaceAll("_", " "),
      "Stage timing": Object.entries(state.job.metrics?.stage_seconds || {})
        .map(([key, value]) => `${key} ${value}s`)
        .join(" · "),
    };
    Object.entries(values)
      .filter(([, value]) => value)
      .forEach(([label, value]) => {
        details.append(element("dt", "", label), element("dd", "", value));
      });
    panel.append(details);
    warnings.forEach((warning) => panel.append(element("p", "error", warning)));
    return;
  }
  const rows = tab === "transcript" ? state.analysis.speech : state.plan.clips;
  for (const row of rows) {
    const isClip = tab === "highlights";
    const start = isClip ? row.output_start : row.start;
    const button = element("button", "evidence-row");
    button.type = "button";
    const copy = element("span", "", isClip ? row.reason : row.text);
    if (isClip)
      copy.append(
        element(
          "small",
          "",
          `${stamp(row.source_start)}–${stamp(row.source_end)} source · ${[row.scene_id, ...row.speech_ids].join(", ")}`,
        ),
      );
    button.append(element("span", "", stamp(start)), copy);
    button.addEventListener("click", () => jump(start, isClip));
    panel.append(button);
  }
  if (!rows.length)
    panel.append(element("p", "empty", "No speech segments were found."));
}

async function openResult(revision) {
  const [plan, analysis] = await Promise.all([
    api(artifact("plan.json")),
    api(artifact("analysis.json")),
  ]);
  if (revision !== state.revision) return;
  state.plan = plan;
  state.analysis = analysis;
  const { duration, width, height } = analysis.media;
  Object.assign(state.source, { duration, width, height });
  if (state.source.kind === "archived" && !state.source.url) {
    state.source.url = artifact("source");
    showPlayback(state.source.url, "");
  }
  updateHeader();
  drawTimeline();
  byId("result-title").textContent = plan.title;
  byId("result-detail").textContent =
    `${plan.duration.toFixed(1)} sec · ${plan.clips.length} ${plan.clips.length === 1 ? "highlight" : "highlights"} · ${plan.planner === "llm" ? "LLM planner" : "Local planner"}`;
  byId("download-edit").href = `${artifact("edit.mp4")}?download=true`;
  byId("download-captions").href = `${artifact("captions.srt")}?download=true`;
  byId("download-captions").hidden = !plan.captions.length;
  byId("download-plan").href = `${artifact("plan.json")}?download=true`;
  byId("download-analysis").href = `${artifact("analysis.json")}?download=true`;
  setTab(state.tab);
  byId("result").hidden = false;
}

async function monitorJob(revision) {
  let failures = 0;
  while (revision === state.revision) {
    if (state.job.status === "completed") {
      try {
        await openResult(revision);
      } catch (error) {
        if (revision === state.revision) showError(error.message);
      }
      return;
    }
    if (state.job.status === "failed") return;
    const id = state.job.id;
    await new Promise((resolve) => setTimeout(resolve, failures ? 1800 : 650));
    if (revision !== state.revision) return;
    try {
      const job = await api(`/api/jobs/${id}`);
      if (revision !== state.revision) return;
      state.job = job;
      failures = 0;
      updateProgress();
    } catch (error) {
      if (revision !== state.revision) return;
      failures += 1;
      if (failures >= 4) {
        showError(
          `${error.message} Reopen the job from Recent edits to reconnect.`,
        );
        return;
      }
    }
  }
}

async function generate(event) {
  event.preventDefault();
  if (byId("generate").disabled) return;
  const revision = ++state.revision;
  const payload = new FormData(form);
  payload.set("captions", String(byId("captions").checked));
  payload.set("music", String(byId("music").checked));
  if (state.source.kind === "demo") payload.set("sample", "true");
  else payload.set("video", state.source.file);
  state.busy = true;
  showError();
  updateControls();
  try {
    const job = await api("/api/jobs", { method: "POST", body: payload });
    if (revision !== state.revision) return;
    if (state.exported) showPlayback(state.source.url, state.source.poster);
    state.job = job;
    state.plan = state.analysis = null;
    byId("result").hidden = true;
    drawTimeline();
  } catch (error) {
    if (revision === state.revision) showError(error.message);
    return;
  } finally {
    state.busy = false;
    updateProgress();
  }
  await monitorJob(revision);
}

function switchView(name) {
  byId("workspace").hidden = name !== "workspace";
  byId("history").hidden = name !== "history";
  for (const button of document.querySelectorAll(".nav-button")) {
    const active = button.dataset.view === name;
    button.classList.toggle("current", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (name === "history") void loadHistory();
}

function openHistory(job) {
  if (state.busy) return;
  const source = job.sample
    ? { ...samples, kind: "demo" }
    : {
        kind: "archived",
        name: job.name,
        url:
          job.status === "completed" ? `/api/jobs/${job.id}/files/source` : "",
      };
  selectSource(source);
  state.job = job;
  for (const [key, value] of Object.entries(job.options)) {
    const field = form.elements.namedItem(key);
    if (typeof value === "boolean") field.checked = value;
    else field.value = String(value);
  }
  switchView("workspace");
  updateProgress();
  void monitorJob(state.revision);
}

async function loadHistory() {
  const container = byId("history-list");
  container.replaceChildren(element("p", "empty", "Loading edits…"));
  try {
    const jobs = await api("/api/jobs");
    container.replaceChildren();
    if (!jobs.length)
      container.append(
        element(
          "p",
          "empty",
          "Your edit jobs will appear here after you generate a cut.",
        ),
      );
    for (const job of jobs) {
      const row = element("div", "history-row");
      const detail = element("div");
      const date = new Date(job.created_at).toLocaleString();
      detail.append(
        element("h2", "", job.name),
        element("p", "", `${stageLabels[job.stage] || job.status} · ${date}`),
      );
      const button = element("button", "button secondary", "Open edit");
      button.type = "button";
      button.addEventListener("click", () => openHistory(job));
      row.append(detail, button);
      container.append(row);
    }
  } catch (error) {
    container.replaceChildren(element("p", "error", error.message));
  }
}

function togglePlay() {
  if (!video.paused) video.pause();
  else
    video.play().catch(() => {
      if (video.error) showPreviewError();
    });
}

function showPreviewError() {
  const message = byId("preview-message");
  message.textContent = state.exported
    ? "This browser could not show the export."
    : "This browser could not preview the source. You can still generate an edit.";
  message.hidden = false;
  byId("big-play").hidden = true;
}

function updatePlayButton() {
  icon(byId("play"), video.paused ? "play" : "pause");
  byId("play").setAttribute(
    "aria-label",
    video.paused ? "Play video" : "Pause video",
  );
  byId("big-play").hidden = !video.paused || !byId("preview-message").hidden;
}

byId("upload").addEventListener("click", () => byId("file").click());
byId("file").addEventListener("change", (event) => {
  void acceptFile(event.target.files[0]);
  event.target.value = "";
});
byId("load-demo").addEventListener("click", () =>
  selectSource({ ...samples, kind: "demo" }),
);
const dropzone = byId("dropzone");
dropzone.addEventListener("dragover", (event) => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  dropzone.classList.add("dragging");
});
dropzone.addEventListener("dragleave", (event) => {
  if (!dropzone.contains(event.relatedTarget))
    dropzone.classList.remove("dragging");
});
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragging");
  void acceptFile(event.dataTransfer.files[0]);
});

for (const id of ["play", "big-play"])
  byId(id).addEventListener("click", togglePlay);
video.addEventListener("click", togglePlay);
video.addEventListener("loadedmetadata", () => {
  if (!state.exported) {
    Object.assign(state.source, {
      duration: video.duration,
      width: video.videoWidth,
      height: video.videoHeight,
    });
    updateHeader();
  }
  updatePlayer();
});
for (const event of ["timeupdate", "durationchange", "seeking"])
  video.addEventListener(event, updatePlayer);
for (const event of ["play", "pause", "ended", "emptied"])
  video.addEventListener(event, updatePlayButton);
video.addEventListener("error", showPreviewError);
seek.addEventListener("input", () => {
  if (video.readyState > 0) video.currentTime = Number(seek.value);
});
byId("mute").addEventListener("click", () => {
  video.muted = !video.muted;
  icon(byId("mute"), video.muted ? "mute" : "volume");
  byId("mute").setAttribute(
    "aria-label",
    video.muted ? "Unmute video" : "Mute video",
  );
});
byId("full").addEventListener("click", async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else if (player.requestFullscreen) await player.requestFullscreen();
    else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
  } catch (error) {
    showError(error.message || "Fullscreen is unavailable in this browser.");
  }
});
byId("view-export").addEventListener("click", () => {
  const exported = !state.exported;
  showPlayback(
    exported ? artifact("edit.mp4") : state.source.url,
    exported ? "" : state.source.poster,
    exported,
  );
  player.scrollIntoView({ block: "nearest" });
});
for (const button of document.querySelectorAll("[data-tab]")) {
  button.addEventListener("click", () => setTab(button.dataset.tab));
  button.addEventListener("keydown", (event) => {
    const tabs = [...document.querySelectorAll("[data-tab]")];
    const offset = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!offset && !["Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index =
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? tabs.length - 1
          : (tabs.indexOf(button) + offset + tabs.length) % tabs.length;
    tabs[index].focus();
    setTab(tabs[index].dataset.tab);
  });
}
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => switchView(button.dataset.view));
}
byId("help").addEventListener("click", () => byId("help-dialog").showModal());
form.addEventListener("submit", generate);
player.classList.add("sample");
drawTimeline();
updateControls();

api("/api/status")
  .then((status) => {
    state.maxUpload = status.max_upload_mb;
    state.ffmpeg = status.ffmpeg;
    const mode = byId("system-mode");
    const label = !status.ffmpeg
      ? "Setup needed"
      : status.planner === "llm"
        ? "LLM enabled"
        : "Local mode";
    mode.replaceChildren(element("span"), document.createTextNode(` ${label}`));
    mode.classList.toggle("offline", !status.ffmpeg);
    if (status.model) {
      byId("planner-name").textContent = status.model;
      byId("provider-explanation").textContent =
        "When enabled, the configured LLM receives transcript excerpts, scene timings and numeric audio features. Source media stays on this server.";
    }
    if (!status.ffmpeg)
      showError("FFmpeg and FFprobe must be installed before exporting.");
    updateControls();
  })
  .catch((error) => showError(error.message));

api("/static/demo/waveform.json")
  .then((values) => {
    samples.waveform = values;
    if (state.source.kind === "demo") {
      state.source.waveform = values;
      drawTimeline();
    }
  })
  .catch(() => {});
