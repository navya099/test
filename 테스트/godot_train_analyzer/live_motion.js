// Browser-side snapshot interpolation; no extrapolation.
function interpolateTraces(from, to, alpha) {
  const result = to.data.map(trace => ({
    ...trace, lat: Array.from(trace.lat || []), lon: Array.from(trace.lon || [])
  }));
  if (alpha >= 1 || !from || !from.motion || !to.motion) return result;
  const index = parts => {
    const map = new Map();
    for (const part of parts || []) map.set(part.key, map.has(part.key) ? null : part);
    return map;
  };
  const old = index(from.motion.parts), current = index(to.motion.parts);
  function blend(trace, i, j) {
    for (const axis of ["lat", "lon"]) {
      const a = from.data[trace][axis]?.[i], b = result[trace][axis][j];
      if (Number.isFinite(a) && Number.isFinite(b)) result[trace][axis][j] = a + (b - a) * alpha;
    }
  }
  for (const [key, part] of current) {
    const prev = old.get(key);
    if (!prev || !part) continue;
    // Never animate between different tracks or across discontinuous jumps.
    const dt = Math.max(0, to.motion.sample_s - from.motion.sample_s);
    if (Math.abs(part.center_m - prev.center_m) > 150 * Math.max(dt, 1) + 10) continue;
    // A clipped body can change point count. Resample each side independently.
    if (prev.body_count >= 5 && part.body_count >= 5 &&
        prev.body_count % 2 === 1 && part.body_count % 2 === 1) {
      const n = (prev.body_count - 1) / 2, m = (part.body_count - 1) / 2;
      for (let side = 0; side < 2; side++) {
        for (let j = 0; j < m; j++) {
          const pos = j * (n - 1) / (m - 1);
          const k = Math.floor(pos), t = pos - k;
          const i = prev.body_start + side * n + k;
          const i2 = prev.body_start + side * n + Math.min(k + 1, n - 1);
          const out = part.body_start + side * m + j;
          for (const axis of ["lat", "lon"]) {
            const a = from.data[0][axis][i], b = from.data[0][axis][i2], c = result[0][axis][out];
            if ([a,b,c].every(Number.isFinite)) result[0][axis][out] = (a + (b-a)*t)*(1-alpha)+c*alpha;
          }
        }
      }
      for (const axis of ["lat","lon"]) result[0][axis][part.body_start+part.body_count-1] = result[0][axis][part.body_start];
    }
    if (prev.pin_index >= 0 && part.pin_index >= 0) blend(1, prev.pin_index, part.pin_index);
  }
  return result;
}

function animationDuration(from,to) {
  if (!from?.motion || !to?.motion || from.motion.session !== to.motion.session) return 0;
  const dt = to.motion.sample_s - from.motion.sample_s;
  if (!(dt > 0 && dt <= 3 * to.motion.interval_s)) return 0;
  return Math.min(dt, to.motion.interval_s) * 1000;
}

// Plotly Scattermap redraws can contend with MapLibre pointer gestures.
// Keep the input path independent of polling and give it exclusive use of the map.
function createInteractionGate(cooldownMs = 350) {
  const pointers = new Set();
  let until = -Infinity;
  let resume = false;
  return {
    down(id, now) { pointers.add(id); until = now + cooldownMs; resume = true; },
    up(id, now) {
      if (pointers.delete(id)) until = now + cooldownMs;
    },
    pulse(now) { until = now + cooldownMs; resume = true; },
    reset(now) { pointers.clear(); until = now + cooldownMs; resume = true; },
    blocked(now) { return pointers.size > 0 || now < until; },
    consumeResume() { const value = resume; resume = false; return value; }
  };
}

function startLiveMotion(stateUrl) {
  const container = document.getElementById("map-container");
  const status = document.getElementById("live-status");
  let receivedVersion = -1, staticRevision = -1, pending = null;
  let initialized = false, displayed = null, transition = null, lastDraw = -Infinity;
  let fetchingError = "";
  const gate = createInteractionGate();
  // 10 FPS is a conservative initial budget for full Plotly map trace updates.
  const FRAME_MS = 100;
  let pausedStatus = false;

  container.addEventListener("pointerdown", e => gate.down(e.pointerId, performance.now()), {capture:true, passive:true});
  for (const type of ["pointerup", "pointercancel"]) {
    window.addEventListener(type, e => gate.up(e.pointerId, performance.now()), {capture:true, passive:true});
  }
  // Do not preventDefault or capture the pointer: Plotly owns the gesture.
  for (const type of ["wheel", "dblclick", "keydown"]) {
    container.addEventListener(type, () => gate.pulse(performance.now()), {capture:true, passive:true});
  }
  // Native touch gestures can cancel pointer events before the fingers lift.
  const touchId = "native-touch";
  container.addEventListener("touchstart", () => gate.down(touchId, performance.now()), {capture:true, passive:true});
  for (const type of ["touchend", "touchcancel"]) {
    window.addEventListener(type, e => {
      if (e.touches.length === 0) gate.up(touchId, performance.now());
    }, {capture:true, passive:true});
  }
  window.addEventListener("blur", () => gate.reset(performance.now()));

  async function poll() {
    try {
      const res = await fetch(stateUrl + "?since=" + receivedVersion + "&static_revision=" + staticRevision, {cache:"no-store"});
      if (res.status !== 204) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        const snapshot = await res.json();
        if (snapshot.version !== receivedVersion) {
          pending = snapshot;
          receivedVersion = snapshot.version;
        }
      }
      fetchingError = "";
    } catch (err) {
      fetchingError = err.message;
      status.textContent = "연결 오류 (재시도 중): " + fetchingError;
      status.style.color = "#ff9b9b";
    } finally {
      setTimeout(poll, 100);
    }
  }
  async function update(data, title) {
    const layout = title === undefined ? {} : {"title.text":title};
    await Plotly.update(container, {
      lat:data.map(t=>t.lat || []), lon:data.map(t=>t.lon || []), text:data.map(t=>t.text || [])
    }, layout, [1,2,3]);
  }
  function showStatus(snapshot, moving) {
    if (fetchingError) return;
    status.style.color = "#9fe8a8";
    status.textContent = "갱신 #" + snapshot.version + (moving ? " · 위치 보간 중" : " · 스냅샷") +
      (snapshot.motion ? " · 표시 지연 약 " + snapshot.motion.interval_s + "초 이내(정상 연결 시)" : "");
  }
  async function frame(now) {
    try {
      // Polling continues during gestures, but no Plotly redraw may start.
      if (gate.blocked(now)) {
        if (!pausedStatus && !fetchingError) {
          status.textContent = "지도 조작 중 · 화면 갱신 일시 중지";
          status.style.color = "#ffd38a";
          pausedStatus = true;
        }
        return;
      }
      const resumed = gate.consumeResume();
      if (resumed) {
        pausedStatus = false;
        // Skip stale animation frames; catch up once with the newest snapshot.
        if (transition) {
          transition.duration = 0;
          transition.titlePending = true;
          lastDraw = -Infinity;
        } else if (displayed && !pending) {
          showStatus(displayed, false);
        }
      }
      if (pending && (!initialized || resumed || now-lastDraw >= FRAME_MS)) {
        const snapshot = pending;
        pending = null;
        try {
          if (!initialized || snapshot.static_revision !== staticRevision) {
            if (!snapshot.full) throw new Error("초기 선로 데이터 누락");
            const layout = {...snapshot.layout, uirevision:"live-map", map:{...snapshot.layout.map, uirevision:"live-map"}};
            await Plotly.newPlot(container,snapshot.data,layout,{responsive:true});
            staticRevision = snapshot.static_revision;
            initialized = true;
            displayed = {...snapshot,data:snapshot.data.slice(1)};
            transition = null;
            lastDraw = performance.now();
            showStatus(snapshot,false);
          } else {
            const target = {...snapshot,data:snapshot.full ? snapshot.data.slice(1) : snapshot.data};
            const duration = resumed ? 0 : animationDuration(displayed,target);
            transition = {from:displayed,to:target,start:now,duration,titlePending:true};
          }
        } catch(err) {
          if (!pending) pending = snapshot;
          throw err;
        }
      }
      if (transition && !gate.blocked(performance.now()) && (resumed || now-lastDraw >= FRAME_MS)) {
        const t = transition;
        const alpha = t.duration ? Math.max(0,Math.min(1,(now-t.start)/t.duration)) : 1;
        const data = interpolateTraces(t.from,t.to,alpha);
        if (t.titlePending || alpha >= 1) {
          await update(data,t.titlePending ? t.to.layout?.title?.text || "" : undefined);
        } else {
          // During interpolation only body and marker coordinates change.
          // Avoid resending title, hover labels and collision markers per frame.
          await Plotly.restyle(container, {
            lat: [data[0].lat, data[1].lat],
            lon: [data[0].lon, data[1].lon]
          }, [1,2]);
        }
        t.titlePending = false;
        displayed = {...t.to,data};
        lastDraw = performance.now();
        showStatus(t.to,alpha<1);
        if (alpha >= 1) transition = null;
      }
    } catch(err) {
      console.error("Live map render failed",err);
      status.textContent = "렌더링 오류 (재시도 중): " + err.message;
      status.style.color = "#ff9b9b";
      lastDraw = performance.now();
    } finally {
      requestAnimationFrame(frame);
    }
  }
  poll();
  requestAnimationFrame(frame);
}
