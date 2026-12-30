"""Share the existing workbench implementation and its process state."""

import sys

from eeg_agent_ui import workbench as _impl

sys.modules[__name__] = _impl
