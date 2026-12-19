"""Step 1: case details, voice/typed input, and symptom extraction."""

import array
import hashlib
import io
import os
import wave

import streamlit as st

from modules.asr import transcribe_audio
from modules.llm_extractor import extract_symptoms
from ui.state import clear_result, reset_analysis

try:  # present once modules/asr.py has the garbage filter
    from modules.asr import _looks_like_garbage
except Exception:  # pragma: no cover
    def _looks_like_garbage(text):
        return False


def render_case_info() -> dict:
    """Render gestational week and village/union inputs while keeping defaults."""
    st.subheader("১. রোগীর তথ্য ও বক্তব্য")

    weeks = st.number_input(
        "গর্ভাবস্থার কত সপ্তাহ চলছে? জানা না থাকলে ০ দিন",
        min_value=0,
        max_value=45,
        value=0,
        step=1,
        key="gestational_weeks",
    )
    village = st.text_input(
        "গ্রাম / ইউনিয়ন",
        key="village",
        placeholder="যেমন: চর রাজিবপুর",
    )

    context = {
        "speaker": "mother",
        "pregnancy_status": "pregnant",
        "gestational_weeks": int(weeks) if weeks else None,
        "bp_systolic": None,
        "bp_diastolic": None,
        "village": (village or "").strip(),
    }
    _invalidate_on_context_change(context)
    return context


def _invalidate_on_context_change(context: dict) -> None:
    """Clinical fields feed the triage, so a change voids the old result."""
    key = (
        context["pregnancy_status"],
        context["gestational_weeks"],
        context["bp_systolic"],
        context["bp_diastolic"],
    )
    previous = st.session_state.get("last_context_key")
    st.session_state["last_context_key"] = key
    if previous is not None and previous != key and st.session_state.get("result") is not None:
        clear_result()
        st.info("রোগীর তথ্য পরিবর্তিত হয়েছে। নিচে আবার 'ঝুঁকি মূল্যায়ন করুন' চাপুন।")


def render_speech_input(context: dict) -> None:
    if context.get("speaker") == "health_worker":
        st.write("রোগীর সমস্যাগুলো বলুন অথবা লিখুন।")
    else:
        st.write("আসসালামু আলাইকুম। আমি মাতৃকণ্ঠ। আপনার শরীরের কোনো সমস্যা হচ্ছে? আমাকে বলুন।")

    render_audio_input()
    render_transcript_input(context)


def render_transcript_input(context: dict) -> None:
    """Editable transcript box and the analyse button."""
    st.markdown("#### ✍️ বক্তব্যের লেখা")
    transcript = st.text_area(
        "লেখাটি যাচাই করুন এবং প্রয়োজনে সংশোধন করুন",
        height=130,
        key="transcript_box",
        placeholder="সমস্যাটি এখানে লিখুন...",
    )
    st.session_state["transcript"] = transcript

    if st.button("লেখা বিশ্লেষণ করুন", type="primary", width="stretch"):
        _analyze(transcript.strip(), context)


# --- audio helpers ----------------------------------------------------------

def _audio_bytes(audio):
    """(bytes, suffix) of a recording from st.audio_input / an upload."""
    if audio is None:
        return b"", ".wav"
    try:
        payload = audio.getvalue()
    except Exception:
        payload = audio.read()
    suffix = os.path.splitext(getattr(audio, "name", "") or "")[1].lower() or ".wav"
    return payload or b"", suffix


def _fingerprint(payload: bytes) -> str:
    return hashlib.sha1(payload).hexdigest()


def _check_audio(payload: bytes):
    """('ok'|'warn'|'block', message) for a WAV recording. Other formats pass."""
    try:
        with wave.open(io.BytesIO(payload), "rb") as wf:
            frames, rate = wf.getnframes(), wf.getframerate() or 1
            width, channels = wf.getsampwidth(), wf.getnchannels() or 1
            seconds = frames / float(rate)
            rms = None
            if width == 2:
                data = array.array("h")
                data.frombytes(wf.readframes(min(frames, rate * 20 * channels)))
                if len(data):
                    rms = (sum(s * s for s in data) / len(data)) ** 0.5
    except Exception:
        return "ok", ""

    if seconds < 1.0:
        return "block", "রেকর্ডিং প্রায় খালি। আবার রেকর্ড করে অন্তত কয়েক সেকেন্ড বলুন।"
    if rms is not None and rms < 80:
        return "block", "আওয়াজ প্রায় শোনা যাচ্ছে না। ফোন মুখের কাছে ধরে, শান্ত জায়গায় আবার বলুন।"
    if seconds < 3.0:
        return "warn", (
            f"রেকর্ডিং মাত্র {seconds:.1f} সেকেন্ডের। খুব ছোট রেকর্ডিংয়ে ভুল হতে পারে, "
            "৫-১০ সেকেন্ড ধরে বললে ভালো ফল পাওয়া যায়।"
        )
    if rms is not None and rms < 250:
        return "warn", "আওয়াজ কিছুটা কম। ফোন মুখের কাছে ধরলে ফল ভালো হবে।"
    return "ok", ""


def render_audio_input(show_heading: bool = True) -> None:
    if show_heading:
        st.markdown("#### 🎙️ অডিও ইনপুট")
    audio = st.audio_input("মাইক্রোফোনে কথা বলুন", key="recorded_audio")
    st.caption(
        "নিজের এলাকার ভাষাতেই বলুন। ৫-১০ সেকেন্ড ধরে, ফোন মুখের কাছে রেখে, শান্ত জায়গায় বললে ভালো ফল আসে।"
    )
    if audio is None or not st.button("অডিও থেকে লেখা তৈরি করুন", width="stretch"):
        return

    payload, _suffix = _audio_bytes(audio)
    level, message = _check_audio(payload)
    if level == "block":
        st.error(message)
        return
    if level == "warn":
        st.warning(message)

    with st.spinner("বাংলা কথা শনাক্ত করা হচ্ছে..."):
        transcription = transcribe_audio(audio)

    st.session_state["asr_debug"] = transcription.get("debug") or {
        "engine": None,
        "error": transcription.get("error"),
    }
    st.session_state["asr_audio_hash"] = _fingerprint(payload)

    text = (transcription.get("text") or "").strip() if transcription.get("success") else ""
    if text and _looks_like_garbage(text):
        text = ""

    if not text:
        # Not fatal: the AI can still listen to the recording itself.
        st.session_state["asr_text"] = ""
        st.session_state["transcript_box"] = ""
        st.session_state["transcript"] = ""
        reset_analysis()
        st.warning(
            "কথা থেকে পরিষ্কার লেখা তৈরি হয়নি (আঞ্চলিক ভাষায় এটা হতে পারে)। "
            "তবুও নিচের 'লেখা বিশ্লেষণ করুন' চাপুন, AI সরাসরি রেকর্ডিং শুনে বোঝার চেষ্টা করবে। "
            "অথবা সমস্যাটা নিজে লিখুন।"
        )
        return

    st.session_state["asr_text"] = text
    st.session_state["transcript_box"] = text
    st.session_state["transcript"] = text
    reset_analysis()
    st.success("ট্রান্সক্রিপশন তৈরি হয়েছে। নিচে লেখাটি যাচাই করুন।")


def _audio_for_analysis(transcript: str):
    """
    (bytes, suffix) of the recording to hand to the AI, or None.

    The recording is used when the text box is empty (ASR failed) or still holds
    exactly what ASR produced for THIS recording. If the user rewrote the text,
    that text is trusted and the audio is left out.
    """
    audio = st.session_state.get("recorded_audio")
    payload, suffix = _audio_bytes(audio)
    if not payload or _check_audio(payload)[0] == "block":
        return None
    if not transcript:
        return payload, suffix
    same_recording = st.session_state.get("asr_audio_hash") == _fingerprint(payload)
    if same_recording and transcript == st.session_state.get("asr_text"):
        return payload, suffix
    return None


def _analyze(transcript: str, context: dict) -> None:
    audio = _audio_for_analysis(transcript)
    if not transcript and audio is None:
        st.error("আগে কথা বলুন অথবা সমস্যাটি লিখুন।")
        return
    reset_analysis()
    with st.spinner("লক্ষণগুলো বিশ্লেষণ করা হচ্ছে..."):
        ext = extract_symptoms(transcript, context=context, audio=audio)
    st.session_state["extraction"] = ext

    # Keep a text version of the case: follow-up answers are appended to it.
    base = transcript or ext.get("heard") or ext.get("standard_bangla") or ""
    if _looks_like_garbage(base):
        base = ext.get("standard_bangla") or ""
    st.session_state["transcript"] = base
    # Rerun so the stepper and voice panel (drawn earlier on the page) move to step 2.
    st.rerun()