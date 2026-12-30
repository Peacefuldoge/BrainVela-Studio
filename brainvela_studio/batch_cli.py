"""Share the existing batch_cli implementation and its process state."""

import sys

from eeg_agent_ui import batch_cli as _impl

if __name__ == "__main__":
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
