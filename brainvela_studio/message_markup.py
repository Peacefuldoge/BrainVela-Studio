"""Share the existing message_markup implementation and its process state."""

import sys

from eeg_agent_ui import message_markup as _impl

sys.modules[__name__] = _impl
