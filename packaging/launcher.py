"""Entry point for the packaged Text Recap.app: start the local server and open the browser."""
from text_recap.server import serve

serve(open_browser=True)
