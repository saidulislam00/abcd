"""Live voice wave for the stage panel.

While st.audio_input is recording, this invisible component opens its own
read-only mic stream, runs it through a Web Audio AnalyserNode and drives the
height of the `.mk-stage-wave` bars from her real voice. Recording itself is
untouched (still st.audio_input). If the mic or Web Audio is unavailable, the
CSS-only "recording" animation in theme.css stays as the fallback.
"""

import streamlit as st

_JS = """
export default function (component) {
  const doc = document;
  const state = (window.__mkVoiceViz = window.__mkVoiceViz || {});
  if (state.observer) return () => {};

  const stage = () => doc.querySelector(".st-key-mk_stage");
  const isRecording = () =>
    !!doc.querySelector('.st-key-mk_stage button[aria-label="Stop recording"]');
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  async function start() {
    if (state.ctx || reduced) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.75;
      ctx.createMediaStreamSource(stream).connect(analyser);
      Object.assign(state, { stream, ctx, analyser, buf: new Uint8Array(analyser.frequencyBinCount) });
      stage()?.classList.add("is-live");
      loop();
    } catch (e) {
      stop();
    }
  }

  function loop() {
    if (!state.analyser) return;
    const bars = doc.querySelectorAll(".st-key-mk_stage .mk-stage-wave i");
    state.analyser.getByteFrequencyData(state.buf);
    const n = bars.length || 1;
    // voice energy sits in the low bins; mirror so the middle bar is loudest
    bars.forEach((bar, i) => {
      const dist = Math.abs(i - (n - 1) / 2) / ((n - 1) / 2 || 1);
      const bin = 2 + Math.floor(dist * 28);
      const v = state.buf[bin] / 255;
      bar.style.transform = "scaleY(" + Math.max(0.18, Math.min(1, v * 1.4)).toFixed(3) + ")";
    });
    state.raf = requestAnimationFrame(loop);
  }

  function stop() {
    if (state.raf) cancelAnimationFrame(state.raf);
    state.stream?.getTracks().forEach((t) => t.stop());
    state.ctx?.close().catch(() => {});
    delete state.raf; delete state.stream; delete state.ctx; delete state.analyser;
    stage()?.classList.remove("is-live");
    doc.querySelectorAll(".mk-stage-wave i").forEach((b) => (b.style.transform = ""));
  }

  function sync() {
    if (isRecording()) start();
    else if (state.ctx) stop();
  }

  state.observer = new MutationObserver(sync);
  state.observer.observe(doc.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-label"] });
  sync();
  return () => {};
}
"""

_VOICE_VIZ = st.components.v2.component(
    "mk_voice_viz",
    html="<span></span>",
    js=_JS,
)


def render_voice_viz() -> None:
    """Mount once per page; it watches the recorder and animates the stage wave."""
    _VOICE_VIZ(key="mk_voice_viz")
