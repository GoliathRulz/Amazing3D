import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
STAGES = (
    'creaturecut',
    'creatureskin',
    'creaturelimbs',
    'creatureshapes',
    'creatureprops',
)
for stage in STAGES:
    importlib.import_module(stage)
