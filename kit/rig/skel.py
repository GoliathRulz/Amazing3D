import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
STAGES = (
    'skelbones',
    'skelweights',
)
for stage in STAGES:
    importlib.import_module(stage)
