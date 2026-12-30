"""Share the existing catalog implementation and its process state."""

import sys

from eeg_agent_ui import catalog as _impl

sys.modules[__name__] = _impl
