"""Share the existing counts implementation and its process state."""

import sys

from eeg_agent_ui import counts as _impl

sys.modules[__name__] = _impl
