"""Share the existing records implementation and its process state."""

import sys

from eeg_agent_ui import records as _impl

sys.modules[__name__] = _impl
