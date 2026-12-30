"""Share the existing web_launcher implementation and its process state."""

import sys

from eeg_agent_ui import web_launcher as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
