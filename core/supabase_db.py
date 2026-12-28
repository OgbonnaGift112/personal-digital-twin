import os
import streamlit as st
from supabase import create_client, Client


def _get_secret(name: str) -> str:
    val = os.getenv(name, "")
    if not val:
        try:
            val = st.secrets.get(name, "")
        except Exception:
            val = ""
    return val


@st.cache_resource
def get_supabase() -> Client | None:
    url = _get_secret("SUPABASE_URL")
    key = _get_secret("SUPABASE_KEY")
    if not url or not key:
        return None
    return create_client(url, key)


def is_supabase_enabled() -> bool:
    return get_supabase() is not None