"""Share the existing transform_results implementation and its process state."""

import sys

from eeg_agent_ui import transform_results as _impl

sys.modules[__name__] = _impl
