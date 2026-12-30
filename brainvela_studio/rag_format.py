"""Share the existing rag_format implementation and its process state."""

import sys

from eeg_agent_ui import rag_format as _impl

sys.modules[__name__] = _impl
