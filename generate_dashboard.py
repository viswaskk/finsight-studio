#!/usr/bin/env python3
"""
FinSight Studio - Dashboard Generator Runner
Thin wrapper that redirects execution to the modular finsight.dashboard module.
"""

import os
import sys

# Add the src directory to path so finsight package resolves without requiring install
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from finsight.dashboard import main  # noqa: E402

if __name__ == "__main__":
    main()
