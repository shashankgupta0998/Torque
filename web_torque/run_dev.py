"""Dev server runner — sets PYTHONPATH so uvicorn's reloader subprocess can find `app`."""
import os
import sys

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

# Set for the current process
sys.path.insert(0, PROJECT_DIR)
os.chdir(PROJECT_DIR)

# Set for any child processes (uvicorn reload subprocess)
os.environ["PYTHONPATH"] = PROJECT_DIR

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        reload_dirs=[PROJECT_DIR],
    )
