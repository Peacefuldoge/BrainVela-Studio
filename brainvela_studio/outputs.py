"""Share the existing outputs implementation and its process state."""

import sys

from eeg_agent_ui import outputs as _impl

sys.modules[__name__] = _impl
