"""Run the public workspace, including publisher search and evidence review.

Keep the review, proposed experiment, and decision history in a separate
temporary database for each browser session. Run trace can export that history.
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
