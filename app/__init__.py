"""AgentRed Service: a REST API, a database and report storage around the AgentRed engine.

The engine (the folder named engine) is the original multi-agent red teaming system.
Its modules import each other by plain names such as "from config import ...", so the
engine folder is added to the import path here, before any other module needs it.
"""
import os
import sys

__version__ = "1.0.0"

# Folder that holds the unchanged AgentRed modules (state, commander, attackers, judge, report ...).
ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)
