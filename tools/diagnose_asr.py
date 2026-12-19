"""
tools/diagnose_asr.py

Run from the repo root:
    python tools/diagnose_asr.py path/to/clip.wav

It tells you, engine by engine, whether the key exists, whether the API call
works, what text came back, and whether the text looks like garbage.
Nothing else in the app is touched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    if len(sys.argv) < 2:
        print("ব্যবহার: python tools/diagnose_asr.py clip.wav")
        return

    path = Path(sys.argv[1])
    payload = path.read_bytes()
    suffix = path.suffix.lower() or ".wav"
    print(f"ফাইল: {path.name}  ({len(payload)/1024:.0f} KB)")

    # 1) audio itself
    try:
        from modules.dialect_understanding import check_audio_quality

        ok, msg = check_audio_quality(payload)
        print("অডিও মান:", "ঠিক আছে" if ok else f"সমস্যা -> {msg}")
    except Exception as exc:
        print("অডিও মান যাচাই করা যায়নি:", exc)

    from modules import asr

    engines = [
        ("groq", asr._get_groq_key, asr._transcribe_with_groq),
        ("elevenlabs", asr._get_elevenlabs_key, asr._transcribe_with_elevenlabs),
        ("gemini", lambda: asr._get_gemini_settings()[0], asr._transcribe_with_gemini),
        ("whisper(local)", lambda: "local", asr._transcribe_with_whisper),
    ]

    print("\n" + "=" * 60)
    for name, key_fn, run in engines:
        print(f"\n[{name}]")
        if not key_fn():
            print("  key নেই -> বাদ (secrets.toml বা env-এ দিন)")
            continue
        try:
            text, err = run(payload, suffix)
        except Exception as exc:
            print("  ক্র্যাশ:", exc)
            continue
        if err:
            print("  ত্রুটি:", err)
        if text:
            bad = asr._looks_like_garbage(text)
            print("  লেখা :", text)
            print("  মূল্যায়ন:", "অর্থহীন/ভুল output" if bad else "দেখতে ঠিক")

    print("\n" + "=" * 60)
    print("এই ফল পাঠালে বোঝা যাবে কোন engine কেন ব্যর্থ হচ্ছে।")


if __name__ == "__main__":
    main()
