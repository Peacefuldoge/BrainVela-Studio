"""Share the existing operations implementation and its process state."""

import sys

from eeg_agent_ui import operations as _impl

sys.modules[__name__] = _impl
