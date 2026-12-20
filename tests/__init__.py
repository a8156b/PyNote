"""测试包：在导入 pynote 前固定临时数据目录与离屏 Qt。"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYNOTE_DATA_DIR", tempfile.mkdtemp(prefix="pynote-tests-"))
