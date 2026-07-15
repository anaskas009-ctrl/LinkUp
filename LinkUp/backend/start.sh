#!/bin/bash
# LinkUp backend ko start karne ke liye:  bash start.sh
cd "$(dirname "$0")"
pip install -r requirements.txt --break-system-packages 2>/dev/null || pip install -r requirements.txt
python3 run.py
