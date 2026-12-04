#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdf_parse.py — run.py 的兼容入口（部分用例/规范要求该脚本名）。

用法与 run.py 完全一致：
  python scripts/pdf_parse.py --input /input --out /app/output
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    import run
    return run.main()


if __name__ == "__main__":
    sys.exit(main())
