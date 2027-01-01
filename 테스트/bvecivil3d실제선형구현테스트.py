#!/usr/bin/env python3
"""GUI 실행용. 코드는 저장소의 civil3d_bve_converter/civil3d_bve 패키지에 있다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'civil3d_bve_converter'))
from civil3d_bve.gui import main

if __name__ == '__main__': main()
