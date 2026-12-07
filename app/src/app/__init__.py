from pathlib import Path
import sys


def main() -> None:
    from streamlit.web.cli import main as streamlit_main

    entrypoint = Path(__file__).with_name("streamlit_app.py")
    sys.argv = ["streamlit", "run", str(entrypoint), *sys.argv[1:]]
    streamlit_main()
