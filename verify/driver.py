"""agent-containers' published flow; the image is the one compose built and the declaration this checkout's."""
import os
import sys
from pathlib import Path

from agent_containers import images
from agent_containers.declaration import load

images.fetch_declaration = lambda repo: load(Path(os.environ["DECLARATION"]))
images.pull = lambda runtime, ref: None

from agent_containers.cli import main  # noqa: E402

argv = sys.argv[1:]
if argv[0] in ("run", "serve"):
    argv[1:1] = ["--repo", "learningequality/kolibri"]
sys.exit(main(argv))
