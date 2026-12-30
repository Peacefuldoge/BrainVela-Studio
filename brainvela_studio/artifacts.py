"""Share the existing artifacts implementation and its process state."""

import sys

from eeg_agent_ui import artifacts as _impl

sys.modules[__name__] = _impl
