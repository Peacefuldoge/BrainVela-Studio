"""Share the existing workspace implementation and its process state."""

import sys

from eeg_agent_ui import workspace as _impl

sys.modules[__name__] = _impl
