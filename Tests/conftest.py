"""Let pytest import amr_sched directly and avoid Windows WMI COM deadlocks on scientific imports."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amr_sched._platform_wmi import disable_windows_wmi_query  # noqa: E402

disable_windows_wmi_query()
