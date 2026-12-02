"""Run the final demo workspace and the public Binder decision record.

Private decisions use a separate temporary database for each browser session.
The published case reads only the checked-in, public evidence artifact.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st

from app import main
from idea_diligence.storage import use_visitor_database


if "visitor_workspace" not in st.session_state:
    st.session_state.visitor_workspace = TemporaryDirectory(prefix="idea-diligence-")

with use_visitor_database(Path(st.session_state.visitor_workspace.name) / "workspace.sqlite3"):
    main()
