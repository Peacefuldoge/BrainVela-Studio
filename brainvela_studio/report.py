"""Share the existing report implementation and its process state."""

import sys

from eeg_agent_ui import report as _impl

sys.modules[__name__] = _impl
