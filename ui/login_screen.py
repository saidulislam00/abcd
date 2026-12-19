from pathlib import Path
import streamlit as st
from modules import auth

LOGO_SVG_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo.svg"


def get_current_user() -> dict | None:
    user = st.session_state.get("auth_user")
    return user if isinstance(user, dict) else None


def logout_user() -> None:
    for key in ("auth_user", "selected_role_card"):
        st.session_state.pop(key, None)
    st.rerun()


def _render_welcome_header() -> None:
    svg_html = ""
    if LOGO_SVG_PATH.exists():
        svg_html = LOGO_SVG_PATH.read_text(encoding="utf-8")

    st.markdown(
        f"""
        <div class="mk-hero" style="margin-bottom: 18px;">
            <div style="display:flex; justify-content:center; margin-bottom:10px;">
                <div class="mk-brand" style="padding:0; justify-content:center;">
                    {svg_html}
                    <div style="text-align:left;">
                        <div class="mk-brand-name">মাতৃকণ্ঠ</div>
                        <div class="mk-brand-tag">Smart Maternal Healthcare &amp; Emergency Response</div>
                    </div>
                </div>
            </div>
            <div class="mk-title">স্বাগতম! আপনার ভূমিকা নির্বাচন করুন</div>
            <div class="mk-sub">
                নিরাপদ মাতৃস্বাস্থ্য পরামর্শ, ভয়েস লক্ষণ যাচাই ও জরুরি স্বাস্থ্যসেবায় যুক্ত হতে
                মা অথবা স্বাস্থ্যকর্মী হিসেবে লগইন করুন।
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_first_screen_login() -> bool:
    """
    First-screen role-based login gate.
    Returns True when a user is authenticated; otherwise stops further app rendering.
    """
    auth.init_db()
    auth.ensure_demo_worker()

    if get_current_user() is not None:
        return True

    _render_welcome_header()

    if "selected_role_card" not in st.session_state:
        st.session_state["selected_role_card"] = "mother"

    col1, col2 = st.columns(2, gap="medium")

    with col1:
        st.markdown(
            """
            <div style="padding:18px; border-radius:20px; border:1px solid rgba(20,184,166,0.35); background:rgba(20,184,166,0.06); margin-bottom:8px;">
                <div style="font-size:1.2rem; font-weight:700;">মা (Pregnant Woman)</div>
                <div style="font-size:0.95rem; opacity:0.85; margin-top:4px;">
                    নিজের অ্যাকাউন্টে লগইন বা রেজিস্ট্রেশন করুন, গর্ভাবস্থার তথ্য দেখুন,
                    কথা বলে সমস্যা জানান ও জরুরি সহায়তা নিন।
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("মা হিসেবে এগিয়ে যান", key="pick_mother", use_container_width=True, type="primary" if st.session_state["selected_role_card"] == "mother" else "secondary"):
            st.session_state["selected_role_card"] = "mother"
            st.rerun()

    with col2:
        st.markdown(
            """
            <div style="padding:18px; border-radius:20px; border:1px solid rgba(20,184,166,0.35); background:rgba(56,189,248,0.06); margin-bottom:8px;">
                <div style="font-size:1.2rem; font-weight:700;">স্বাস্থ্যকর্মী (Health Worker)</div>
                <div style="font-size:0.95rem; opacity:0.85; margin-top:4px;">
                    নির্ধারিত ইউজারনেম ও পাসওয়ার্ড দিয়ে লগইন করুন, ঝুঁকিপূর্ণ কেস মনিটর
                    করুন এবং মেডিকেল রেকর্ড আপডেট করুন।
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("স্বাস্থ্যকর্মী হিসেবে এগিয়ে যান", key="pick_hw", use_container_width=True, type="primary" if st.session_state["selected_role_card"] == "health_worker" else "secondary"):
            st.session_state["selected_role_card"] = "health_worker"
            st.rerun()

    st.divider()

    selected_role = st.session_state["selected_role_card"]

    if selected_role == "mother":
        tab_login, tab_register = st.tabs(["লগইন করুন (মা)", "নতুন অ্যাকাউন্ট তৈরি করুন (মা)"])

        with tab_login:
            with st.form("first_screen_mother_login"):
                phone = st.text_input("মোবাইল নম্বর", placeholder="01712345678")
                password = st.text_input("পাসওয়ার্ড", type="password")
                ok = st.form_submit_button("লগইন", type="primary", use_container_width=True)
                if ok:
                    user, err = auth.authenticate("mother", phone, password)
                    if err:
                        st.error(err)
                    else:
                        st.session_state["auth_user"] = user
                        st.rerun()

        with tab_register:
            with st.form("first_screen_mother_register"):
                full_name = st.text_input("পূর্ণ নাম", placeholder="যেমন: তানিয়া আক্তার")
                phone = st.text_input("মোবাইল নম্বর", placeholder="01712345678")
                password = st.text_input("পাসওয়ার্ড (কমপক্ষে ৬ অক্ষর)", type="password")
                confirm = st.text_input("পাসওয়ার্ড পুনরায় লিখুন", type="password")
                ok = st.form_submit_button("অ্যাকাউন্ট খুলুন", type="primary", use_container_width=True)
                if ok:
                    if password != confirm:
                        st.error("দুটি পাসওয়ার্ড এক হয়নি।")
                    else:
                        user, err = auth.register_mother(full_name, phone, password)
                        if err:
                            st.error(err)
                        else:
                            st.session_state["auth_user"] = user
                            st.rerun()

    else:
        st.info("ডেমো স্বাস্থ্যকর্মী অ্যাকাউন্ট — ইউজারনেম: `demo`, পাসওয়ার্ড: `demo1234`")
        with st.form("first_screen_hw_login"):
            username = st.text_input("ইউজারনেম / আইডি", placeholder="demo")
            password = st.text_input("পাসওয়ার্ড", type="password")
            ok = st.form_submit_button("স্বাস্থ্যকর্মী লগইন", type="primary", use_container_width=True)
            if ok:
                user, err = auth.authenticate("health_worker", username, password)
                if err:
                    st.error(err)
                else:
                    st.session_state["auth_user"] = user
                    st.rerun()

    return False