"""Share the existing web_assets implementation and its process state."""

import sys

from eeg_agent_ui import web_assets as _impl

sys.modules[__name__] = _impl
