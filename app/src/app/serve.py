from pathlib import Path

import streamlit as st
from starlette.routing import Route

from app.browser_session import BRIDGE_PATH, exchange_browser_session

base_path = st.get_option("server.baseUrlPath").strip("/")
session_path = f"/{base_path}{BRIDGE_PATH}" if base_path else BRIDGE_PATH

app = st.App(
    Path(__file__).with_name("streamlit_app.py"),
    routes=[Route(session_path, exchange_browser_session, methods=["POST", "DELETE"])],
)
