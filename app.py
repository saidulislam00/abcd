"""মাতৃকণ্ঠ / Matrikontho: Streamlit entry point.

Each screen lives in ui/; clinical logic lives in modules/.
"""

from html import escape
from pathlib import Path
import streamlit as st

st.set_page_config(page_title="মাতৃকণ্ঠ | Matrikontho", page_icon="🌸", layout="wide")

from modules import auth  # noqa: E402
from modules.care_workflow import (  # noqa: E402
    NEARBY_HOSPITALS,
    get_hospital_by_id,
    init_care_db,
    list_cases_for_mother,
    list_cases_for_worker,
    record_bp_and_send_to_doctor,
    save_moderate_followup,
    submit_mother_case,
)
from modules.database import init_db  # noqa: E402
from ui.confirm import render_confirm  # noqa: E402
from ui.dashboard import render_dashboard  # noqa: E402
from ui.debug import render_debug_sidebar  # noqa: E402
from ui.header import load_stylesheet, render_header  # noqa: E402
from ui.limitations import render_limitations  # noqa: E402
from ui.record import render_audio_input, render_case_info, render_transcript_input  # noqa: E402
from ui.referral import render_referral  # noqa: E402
from ui.result import render_result  # noqa: E402
from ui.state import init_state  # noqa: E402
from ui.voice_viz import render_voice_viz  # noqa: E402
from ui.theme import MIC_SVG, current_step, render_stepper  # noqa: E402

LOGO_SVG_PATH = Path(__file__).resolve().parent / "assets" / "logo.svg"
_LOGO_LIGHT_PATH = Path(__file__).resolve().parent / "assets" / "logo-light.svg"
# Pale copy of the logo for the plum voice panel.
_LOGO_LIGHT_SVG = (
    _LOGO_LIGHT_PATH.read_text(encoding="utf-8").strip().replace("\n", "")
    if _LOGO_LIGHT_PATH.exists()
    else ""
)


def apply_theme_css() -> None:
    """Load custom theme layer after base stylesheet if present."""
    theme_path = Path(__file__).resolve().parent / "assets" / "theme.css"
    if theme_path.exists():
        st.markdown(
            f"<style>{theme_path.read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True,
        )


def render_animated_logo(title: str = "মাতৃকণ্ঠ", tagline: str = "Matrikontho") -> None:
    """Render logo.svg inside .mk-brand so theme.css animations apply."""
    if LOGO_SVG_PATH.exists():
        svg_content = LOGO_SVG_PATH.read_text(encoding="utf-8").strip()
        html = (
            f'<div class="mk-brand">'
            f'{svg_content}'
            f'<div>'
            f'<div class="mk-brand-name">{title}</div>'
            f'<div class="mk-brand-tag">{tagline}</div>'
            f'</div>'
            f'</div>'
        )
        st.markdown(html, unsafe_allow_html=True)


def _complete_login(user: dict) -> None:
    user_data = dict(user)
    if user_data.get("role") == "health_worker":
        user_data["notification_on"] = True
        st.session_state["hw_notification_on"] = True
    st.session_state["auth_user"] = user_data
    st.rerun()


def _render_first_screen_login() -> bool:
    """First-screen role-based login & registration for Mother and Health Worker."""
    auth.init_db()
    auth.ensure_demo_worker()
    init_care_db()

    if st.session_state.get("auth_user"):
        return True

    _, login_col, _ = st.columns([1, 1.6, 1])
    with login_col:
        render_animated_logo(
            title="মাতৃকণ্ঠ",
            tagline="Smart Maternal Healthcare & Emergency Response",
        )
        st.markdown("### লগইন / রেজিস্ট্রেশন")
        st.caption("অ্যাপে প্রবেশ করতে মা অথবা স্বাস্থ্যকর্মী হিসেবে লগইন বা রেজিস্ট্রেশন করুন।")

        if "selected_login_role" not in st.session_state:
            st.session_state["selected_login_role"] = "mother"

        col1, col2 = st.columns(2, gap="medium")
        with col1:
            st.markdown("#### মা (Pregnant Woman)")
            st.caption("নিজের মোবাইল নম্বর ও পাসওয়ার্ড দিয়ে লগইন বা নতুন অ্যাকাউন্ট খুলুন।")
            if st.button(
                "মা হিসেবে এগিয়ে যান",
                key="role_btn_mother",
                use_container_width=True,
                type="primary" if st.session_state["selected_login_role"] == "mother" else "secondary",
            ):
                st.session_state["selected_login_role"] = "mother"
                st.rerun()

        with col2:
            st.markdown("#### স্বাস্থ্যকর্মী (Health Worker)")
            st.caption("নতুন স্বাস্থ্যকর্মী অ্যাকাউন্ট খুলুন বা নির্ধারিত ইউজারনেম ও পাসওয়ার্ডে লগইন করুন।")
            if st.button(
                "স্বাস্থ্যকর্মী হিসেবে এগিয়ে যান",
                key="role_btn_hw",
                use_container_width=True,
                type="primary" if st.session_state["selected_login_role"] == "health_worker" else "secondary",
            ):
                st.session_state["selected_login_role"] = "health_worker"
                st.rerun()

        st.divider()

        selected_role = st.session_state["selected_login_role"]

        if selected_role == "mother":
            tab_login, tab_register = st.tabs(["লগইন (মা)", "নতুন অ্যাকাউন্ট (মা)"])

            with tab_login:
                with st.form("mother_login_form"):
                    phone = st.text_input("মোবাইল নম্বর", placeholder="01712345678")
                    password = st.text_input("পাসওয়ার্ড", type="password")
                    submitted = st.form_submit_button("লগইন করুন", type="primary", use_container_width=True)
                    if submitted:
                        user, err = auth.authenticate("mother", phone, password)
                        if err:
                            st.error(err)
                        else:
                            _complete_login(user)

            with tab_register:
                with st.form("mother_register_form"):
                    full_name = st.text_input("পূর্ণ নাম", placeholder="যেমন: তানিয়া আক্তার")
                    phone = st.text_input("মোবাইল নম্বর", placeholder="01712345678")
                    password = st.text_input("পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)", type="password")
                    confirm = st.text_input("পাসওয়ার্ড পুনরায় লিখুন", type="password")
                    submitted = st.form_submit_button("অ্যাকাউন্ট তৈরি করুন", type="primary", use_container_width=True)
                    if submitted:
                        if password != confirm:
                            st.error("দুটি পাসওয়ার্ড এক হয়নি।")
                        else:
                            user, err = auth.register_mother(full_name, phone, password)
                            if err:
                                st.error(err)
                            else:
                                _complete_login(user)

        else:
            tab_hw_login, tab_hw_register = st.tabs(["লগইন (স্বাস্থ্যকর্মী)", "নতুন অ্যাকাউন্ট (স্বাস্থ্যকর্মী)"])

            with tab_hw_login:
                st.info("ডেমো স্বাস্থ্যকর্মী: ইউজারনেম `demo`, পাসওয়ার্ড `demo1234`")
                with st.form("hw_login_form"):
                    username = st.text_input("ইউজারনেম", placeholder="demo")
                    password = st.text_input("পাসওয়ার্ড", type="password")
                    submitted = st.form_submit_button("স্বাস্থ্যকর্মী লগইন", type="primary", use_container_width=True)
                    if submitted:
                        user, err = auth.authenticate("health_worker", username, password)
                        if err:
                            st.error(err)
                        else:
                            _complete_login(user)

            with tab_hw_register:
                st.caption("রেজিস্ট্রেশন ও লগইনের পর আপনার নোটিফিকেশন স্বয়ংক্রিয়ভাবে চালু (ON) থাকবে।")
                with st.form("hw_register_form"):
                    full_name = st.text_input("পূর্ণ নাম", placeholder="যেমন: নুসরাত জাহান")
                    username = st.text_input("ইউজারনেম", placeholder="যেমন: nusrat_hw")
                    designation = st.text_input("পদবি", placeholder="যেমন: সিনিয়র স্টাফ নার্স / FWV")
                    health_complex = st.text_input("হাসপাতাল / স্বাস্থ্য কমপ্লেক্স", placeholder="যেমন: কুমিল্লা সদর হাসপাতাল")
                    assigned_area = st.text_input("নির্ধারিত এলাকা", placeholder="যেমন: সদর দক্ষিণ")
                    phone = st.text_input("মোবাইল নম্বর", placeholder="01712345678")
                    password = st.text_input("পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)", type="password")
                    confirm = st.text_input("পাসওয়ার্ড পুনরায় লিখুন", type="password")
                    submitted = st.form_submit_button("স্বাস্থ্যকর্মী অ্যাকাউন্ট খুলুন", type="primary", use_container_width=True)
                    if submitted:
                        if password != confirm:
                            st.error("দুটি পাসওয়ার্ড এক হয়নি।")
                        else:
                            user, err = auth.register_health_worker(
                                full_name=full_name,
                                username=username,
                                password=password,
                                designation=designation,
                                health_complex=health_complex,
                                phone=phone,
                                assigned_area=assigned_area,
                            )
                            if err:
                                st.error(err)
                            else:
                                _complete_login(user)

    return False


def _render_user_sidebar() -> None:
    user = st.session_state.get("auth_user")
    if not user:
        return

    with st.sidebar:
        st.markdown(f"**{user['full_name']}**")
        st.caption("ভূমিকা: মা" if user["role"] == "mother" else "ভূমিকা: স্বাস্থ্যকর্মী")
        if user["role"] == "health_worker":
            st.success("নোটিফিকেশন: চালু (ON)")
            if user.get("designation"):
                st.caption(f"পদবি: {user['designation']}")
            if user.get("health_complex"):
                st.caption(f"হাসপাতাল/স্বাস্থ্য কমপ্লেক্স: {user['health_complex']}")
            if user.get("assigned_area"):
                st.caption(f"নির্ধারিত এলাকা: {user['assigned_area']}")
            if user.get("phone"):
                st.caption(f"মোবাইল: {user['phone']}")
        if st.button("লগআউট", key="logout_btn", use_container_width=True):
            st.session_state.pop("auth_user", None)
            st.rerun()


def _render_voice_stage() -> None:
    """Left 'stage' panel: brand, big mic, the recorder. Sticky on laptops.

    From step 2 on, the panel also shows what she said; on phones (stacked
    layout) the big mic hides so the confirm buttons stay on the first screen.
    """
    user = st.session_state.get("auth_user") or {}
    initial = escape((user.get("full_name") or "ম").strip()[:1])
    step = current_step()
    ext = st.session_state.get("extraction") or {}
    heard = (ext.get("heard") or st.session_state.get("transcript") or "").strip()
    compact = " is-compact" if step > 1 else ""
    bars = "<i></i>" * 11

    heard_html = ""
    if step > 1 and heard:
        heard_html = (
            '<div class="mk-heard">'
            f'<span class="mk-heard-mic">{MIC_SVG}</span>'
            '<div><div class="mk-heard-label">আপনি বলেছেন</div>'
            f'<div class="mk-heard-text">“{escape(heard[:220])}{"…" if len(heard) > 220 else ""}”</div></div>'
            "</div>"
        )

    with st.container(key="mk_stage"):
        st.markdown(
            '<div class="mk-stage-top">'
            f'<div class="mk-stage-brand">{_LOGO_LIGHT_SVG}'
            '<div><div class="mk-stage-name">মাতৃকণ্ঠ</div>'
            '<div class="mk-stage-tag">আপনার কণ্ঠই আপনার সুরক্ষা</div></div></div>'
            f'<div class="mk-avatar" title="{escape(user.get("full_name") or "")}">{initial}</div>'
            "</div>"
            f'<div class="mk-stage-hero{compact}">'
            '<div class="mk-ring-wrap"><span class="mk-ring r1"></span><span class="mk-ring r2"></span>'
            f'<div class="mk-stage-mic">{MIC_SVG}</div></div>'
            '<div class="mk-stage-title"><span class="idle">চাপ দিন এবং আপনার সমস্যা বলুন</span>'
            '<span class="rec">শুনছি… বলতে থাকুন</span>'
            '<span class="think">বুঝার চেষ্টা করছি…</span></div>'
            '<div class="mk-stage-sub">নিজের এলাকার ভাষাতেই বলুন — আমরা শুনছি</div>'
            f'<div class="mk-stage-wave" aria-hidden="true">{bars}</div>'
            "</div>"
            f"{heard_html}",
            unsafe_allow_html=True,
        )
        render_audio_input(show_heading=False)
        render_voice_viz()


def _detect_risk_level(result_obj) -> str:
    if isinstance(result_obj, dict):
        raw = str(result_obj.get("risk_level") or result_obj.get("risk") or "")
    else:
        raw = str(result_obj or "")
    low = raw.lower()
    if "high" in low or "উচ্চ" in low:
        return "High Risk"
    if "moderate" in low or "medium" in low or "মাঝারি" in low:
        return "Moderate Risk"
    return "Low Risk"


def _render_mother_hospital_and_dispatch(context: dict, result_obj, advice=None) -> None:
    """Single clean section for mother's nearest health complex, ambulance & record dispatch."""
    user = st.session_state.get("auth_user") or {}
    risk_level = _detect_risk_level(result_obj)

    st.divider()
    st.markdown("### নিকটস্থ স্বাস্থ্য কমপ্লেক্স, অ্যাম্বুলেন্স ও রেকর্ড পাঠানো")

    hosp_options = {h["id"]: f"{h['name']} ({h['area']})" for h in NEARBY_HOSPITALS}
    selected_hosp_id = st.selectbox(
        "নিকটস্থ স্বাস্থ্য কমপ্লেক্স / হাসপাতাল নির্বাচন করুন",
        options=list(hosp_options.keys()),
        format_func=lambda k: hosp_options[k],
        key="mother_selected_hospital",
    )
    hosp = get_hospital_by_id(selected_hosp_id)

    if risk_level == "High Risk":
        st.error("জরুরি সতর্কতা: উচ্চ ঝুঁকি শনাক্ত হয়েছে। দেরি না করে নিকটস্থ স্বাস্থ্য কমপ্লেক্স/হাসপাতালে যান।")
        st.info(
            f"**নির্বাচিত কেন্দ্র:** {hosp['name']} — {hosp['address']}\n\n"
            f"**অ্যাম্বুলেন্স হেল্পলাইন ({hosp['ambulance_label']}):** `{hosp['ambulance_phone']}` | "
            f"**স্বাস্থ্য বাতায়ন:** `{hosp['health_emergency_phone']}`"
        )
    elif risk_level == "Moderate Risk":
        st.warning("মাঝারি ঝুঁকি: স্বাস্থ্যকর্মী আপনাকে কল করে পরামর্শ দেবেন। রেকর্ড পাঠিয়ে দিন।")
    else:
        st.success("নিম্ন ঝুঁকি: সাধারণ যত্ন ও লক্ষণ পর্যবেক্ষণ করুন; সমস্যা বাড়লে রেকর্ড পাঠান।")

    with st.expander("রেফারেল / পরামর্শ বিস্তারিত", expanded=False):
        try:
            render_referral(context, advice)
        except Exception as exc:
            st.caption(f"রেফারেল তথ্য দেখানো যায়নি: {exc}")

    with st.form("send_mother_record_form"):
        m_name = st.text_input("মায়ের নাম", value=user.get("full_name") or (context or {}).get("name", ""))
        m_phone = st.text_input("মোবাইল নম্বর", value=user.get("phone") or (context or {}).get("phone", ""))
        m_week = st.text_input("গর্ভাবস্থার সপ্তাহ", value=str((context or {}).get("week") or (context or {}).get("gestational_week") or ""))
        m_loc = st.text_input("বর্তমান এলাকা / লোকেশন", value=(context or {}).get("location") or hosp["area"])
        send_btn = st.form_submit_button("রেকর্ড সেভ করে স্বাস্থ্যকর্মীর কাছে পাঠান", type="primary", use_container_width=True)
        if send_btn:
            symptoms = st.session_state.get("confirmed_symptoms") or st.session_state.get("symptoms") or []
            if not isinstance(symptoms, list):
                symptoms = [str(symptoms)]
            transcript = str(
                st.session_state.get("transcript")
                or st.session_state.get("speech_text")
                or ""
            )
            saved = submit_mother_case(
                mother_user=user,
                mother_name=m_name,
                mother_phone=m_phone,
                pregnancy_week=m_week,
                location=m_loc,
                risk_level=risk_level,
                symptoms=symptoms,
                transcript=transcript,
                hospital_id=selected_hosp_id,
            )
            st.success(f"রেকর্ড সংরক্ষিত হয়েছে (Case #{saved['id']})। {saved['routing_note']}")

    my_records = list_cases_for_mother(user)
    if my_records:
        st.markdown("#### আমার সংরক্ষিত রেকর্ড ও অবস্থা")
        for rec in my_records[:5]:
            bp_txt = (
                f"{rec['bp_systolic']}/{rec['bp_diastolic']} mmHg"
                if rec.get("bp_systolic") and rec.get("bp_diastolic")
                else "এখনও মাপা হয়নি"
            )
            doc_txt = (
                f"ডাক্তারের কাছে পাঠানো হয়েছে ({rec.get('doctor_name')})"
                if rec.get("sent_to_doctor")
                else "অপেক্ষমাণ"
            )
            st.caption(
                f"Case #{rec['id']} | ঝুঁকি: **{rec['risk_level']}** | কেন্দ্র: {rec['hospital_name']} | "
                f"অ্যাম্বুলেন্স: `{rec.get('ambulance_phone') or '999'}` | BP: {bp_txt} | অবস্থা: {doc_txt}"
            )


def _render_mother_screen() -> None:
    """Split stage: voice panel on the left, the step-by-step flow on the right."""
    assess_tab, limits_tab = st.tabs(["🎙️ নতুন মূল্যায়ন ও সহায়তা", "ℹ️ সীমাবদ্ধতা"])

    with assess_tab:
        stage_col, flow_col = st.columns([5, 7], gap="large")
        with stage_col:
            _render_voice_stage()
        with flow_col:
            render_stepper()
            st.markdown(
                '<div class="mk-disclaimer">এটি পরীক্ষামূলক স্ক্রিনিং সহায়ক—রোগ নির্ণয় বা চিকিৎসার বিকল্প নয়। '
                "জরুরি সমস্যা হলে AI-এর উত্তরের অপেক্ষা না করে হাসপাতালে যান।</div>",
                unsafe_allow_html=True,
            )
            with st.container(key="mk_card_info"):
                if current_step() == 1:
                    context = render_case_info()
                    render_transcript_input(context)
                else:
                    # Already answered: fold it away so the next step is near the top.
                    with st.expander("✍️ রোগীর তথ্য ও বক্তব্য দেখুন / সম্পাদনা করুন", expanded=False):
                        context = render_case_info()
                        render_transcript_input(context)
            if st.session_state["extraction"] is not None:
                with st.container(key="mk_card_confirm"):
                    render_confirm(context)
            if st.session_state["result"] is not None:
                with st.container(key="mk_card_result"):
                    advice = render_result()
                with st.container(key="mk_card_dispatch"):
                    _render_mother_hospital_and_dispatch(context, st.session_state["result"], advice)

    with limits_tab:
        render_limitations()


def _render_health_worker_dashboard() -> None:
    """Dedicated dashboard exclusively for health workers: case review, BP & doctor handoff, moderate follow-up."""
    user = st.session_state.get("auth_user") or {}

    st.markdown("### 📋 স্বাস্থ্যকর্মী ড্যাশবোর্ড")
    st.caption(
        "স্বাস্থ্যকর্মী নিজে ঝুঁকি নির্ণয় করেন না; মায়েদের রেকর্ড পর্যালোচনা করেন, "
        "উচ্চ ঝুঁকির রোগী হাসপাতালে এলে প্রেশার (BP) মেপে রেকর্ডসহ ডাক্তারের কাছে পাঠান "
        "এবং মাঝারি ঝুঁকিতে ফোনে কল করে পরামর্শ/ফলো-আপ দেন।"
    )

    cases = list_cases_for_worker(user)

    high_cnt = sum(1 for c in cases if c.get("risk_level") == "High Risk")
    mod_cnt = sum(1 for c in cases if c.get("risk_level") == "Moderate Risk")
    low_cnt = sum(1 for c in cases if c.get("risk_level") == "Low Risk")
    sent_cnt = sum(1 for c in cases if c.get("sent_to_doctor"))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("উচ্চ ঝুঁকি", high_cnt)
    m2.metric("মাঝারি ঝুঁকি", mod_cnt)
    m3.metric("নিম্ন ঝুঁকি", low_cnt)
    m4.metric("ডাক্তারে পাঠানো", sent_cnt)

    filter_choice = st.selectbox(
        "ঝুঁকি অনুযায়ী কেস ফিল্টার করুন",
        options=["সব কেস", "উচ্চ ঝুঁকি (High Risk)", "মাঝারি ঝুঁকি (Moderate Risk)", "নিম্ন ঝুঁকি (Low Risk)"],
        key="hw_risk_filter",
    )

    filtered_cases = cases
    if filter_choice == "উচ্চ ঝুঁকি (High Risk)":
        filtered_cases = [c for c in cases if c.get("risk_level") == "High Risk"]
    elif filter_choice == "মাঝারি ঝুঁকি (Moderate Risk)":
        filtered_cases = [c for c in cases if c.get("risk_level") == "Moderate Risk"]
    elif filter_choice == "নিম্ন ঝুঁকি (Low Risk)":
        filtered_cases = [c for c in cases if c.get("risk_level") == "Low Risk"]

    if not filtered_cases:
        st.info("এই ক্যাটাগরিতে কোনো মায়ের রেকর্ড পাওয়া যায়নি।")
        return

    for c in filtered_cases:
        risk_val = c.get("risk_level")
        badge = (
            "🔴 উচ্চ ঝুঁকি (High Risk)"
            if risk_val == "High Risk"
            else ("🟡 মাঝারি ঝুঁকি (Moderate Risk)" if risk_val == "Moderate Risk" else "🟢 নিম্ন ঝুঁকি (Low Risk)")
        )
        with st.expander(f"Case #{c['id']} — {c['mother_name']} ({badge})", expanded=(risk_val == "High Risk")):
            st.write(
                f"**মোবাইল:** {c.get('mother_phone') or 'নেই'} | "
                f"**সপ্তাহ:** {c.get('pregnancy_week') or 'নেই'} | "
                f"**এলাকা:** {c.get('location') or 'নেই'}"
            )
            st.write(
                f"**হাসপাতাল:** {c.get('hospital_name')} | "
                f"**অ্যাম্বুলেন্স হেল্পলাইন:** `{c.get('ambulance_phone') or '999'}`"
            )
            if c.get("transcript"):
                st.write(f"**ভয়েস/বর্ণনা:** {c['transcript']}")
            if c.get("symptoms"):
                st.write(f"**লক্ষণ:** {', '.join(c['symptoms'])}")

            if risk_val == "High Risk":
                st.warning("উচ্চ ঝুঁকির রোগী হাসপাতালে এলে প্রেশার (BP) মেপে রেকর্ডসহ ডাক্তারের কাছে পাঠান।")
                with st.form(f"bp_doctor_form_{c['id']}"):
                    bcol1, bcol2 = st.columns(2)
                    with bcol1:
                        sys_bp = st.number_input(
                            "Systolic BP (mmHg)",
                            min_value=60,
                            max_value=260,
                            value=int(c.get("bp_systolic") or 120),
                            key=f"sys_{c['id']}",
                        )
                    with bcol2:
                        dia_bp = st.number_input(
                            "Diastolic BP (mmHg)",
                            min_value=40,
                            max_value=160,
                            value=int(c.get("bp_diastolic") or 80),
                            key=f"dia_{c['id']}",
                        )
                    bp_note = st.text_input(
                        "প্রেশার / রোগীর অবস্থা নোট",
                        value=c.get("bp_notes") or "",
                        key=f"bpn_{c['id']}",
                    )
                    doc_name = st.text_input(
                        "যে ডাক্তারকে দেখানো হবে (ডাক্তারের নাম/বিভাগ)",
                        value=c.get("doctor_name") or "দায়িত্বরত ডাক্তার",
                        key=f"doc_{c['id']}",
                    )
                    submit_doc = st.form_submit_button(
                        "BP সেভ করে রেকর্ডসহ ডাক্তারের কাছে পাঠান",
                        type="primary",
                        use_container_width=True,
                    )
                    if submit_doc:
                        record_bp_and_send_to_doctor(c["id"], sys_bp, dia_bp, bp_note, doc_name)
                        st.success("মায়ের রেকর্ড ও প্রেশার তথ্য ডাক্তারের কাছে পাঠানো হয়েছে।")
                        st.rerun()

                if c.get("sent_to_doctor"):
                    st.success(
                        f"পাঠানো হয়েছে: BP {c.get('bp_systolic')}/{c.get('bp_diastolic')} mmHg — "
                        f"ডাক্তার: {c.get('doctor_name')}"
                    )

            elif risk_val == "Moderate Risk":
                st.info(f"মাঝারি ঝুঁকি: মাকে কল করে পরামর্শ দিন (নম্বর: `{c.get('mother_phone') or 'নেই'}`)।")
                with st.form(f"mod_followup_form_{c['id']}"):
                    note = st.text_input(
                        "ফোনে পরামর্শ / ফলো-আপ নোট",
                        value=c.get("worker_action_note") or "",
                        key=f"mod_{c['id']}",
                    )
                    save_mod = st.form_submit_button(
                        "পরামর্শ / ফলো-আপ সেভ করুন",
                        type="primary",
                        use_container_width=True,
                    )
                    if save_mod:
                        save_moderate_followup(c["id"], note)
                        st.success("ফলো-আপ পরামর্শ সেভ হয়েছে।")
                        st.rerun()
                if c.get("worker_action_note"):
                    st.caption(f"সর্বশেষ ফলো-আপ নোট: {c['worker_action_note']}")

            else:
                st.caption("নিম্ন ঝুঁকি: প্রয়োজনে ফোনে সহায়তা বা লক্ষণ পর্যবেক্ষণের নির্দেশনা দিন।")


def _render_health_worker_screen() -> None:
    """Dedicated screen flow exclusively for health workers."""
    hw_tab, limits_tab = st.tabs(["📋 স্বাস্থ্যকর্মী ড্যাশবোর্ড", "ℹ️ সীমাবদ্ধতা"])

    with hw_tab:
        _render_health_worker_dashboard()
        with st.expander("সামগ্রিক কেস সারসংক্ষেপ (Dashboard Analytics)", expanded=False):
            render_dashboard()

    with limits_tab:
        render_limitations()


init_db()
init_care_db()
init_state()
load_stylesheet()
apply_theme_css()

if not _render_first_screen_login():
    st.stop()

_render_user_sidebar()

active_user = st.session_state.get("auth_user") or {}
if active_user.get("role") == "health_worker":
    render_header()
    render_animated_logo()
    _render_health_worker_screen()
else:
    _render_mother_screen()

render_debug_sidebar()