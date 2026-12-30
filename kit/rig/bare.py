import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
STAGES = (
    'barebody',
    'bareface',
    'bareclothes',
    'barepieces',
)
for stage in STAGES:
    importlib.import_module(stage)
