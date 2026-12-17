"""Közös elrendezési elemek."""

import re
import unicodedata
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

_HEADER_STYLE = """
<style>
[data-testid="stHeader"] { background: #1e1e28; border-bottom: 1px solid #2c2c38; }
[data-baseweb="popover"] ul, [data-testid="stSelectboxVirtualDropdown"] { background: #282834; }
[class*="st-key-card-"], [data-testid="stForm"] { background: #1e1e28; }
#vg-tooltip-element table tr td.key { text-align: left !important; }
[data-testid="stPageLink-NavLink"] { background: rgba(179, 179, 198, 0.25); border-radius: 10.5px; }
[data-testid="stPageLink-NavLink"]:hover { background: rgba(179, 179, 198, 0.4); }
[data-testid="stButtonGroup"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[aria-checked="true"] * {
  color: #ececf2 !important;
}
[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: rgba(179, 179, 198, 0.25) !important;
}
@media (min-width: 736px) {
  [data-testid="stTopNav"] { padding-left: 4.5rem; }
  [data-testid="stMainBlockContainer"] { padding-top: 5rem; }
}
</style>
"""


def style_header() -> None:
    """A felső menüsáv, a lenyíló lista és a kártyák háttere."""
    st.html(_HEADER_STYLE)


def card(name: str) -> DeltaGenerator:
    """Keretes kártya saját háttérrel; a név az oldalon belül egyedi."""
    slug = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return st.container(border=True, key="card-" + re.sub(r"[^a-z0-9]+", "-", slug).strip("-"))


def chart_card(title: str, chart: Any) -> None:
    """Diagram kártyán, címmel; a Streamlit saját diagramtémája kikapcsolva."""
    with card(title):
        st.subheader(title, anchor=False)
        st.altair_chart(chart, width="stretch", theme=None)
