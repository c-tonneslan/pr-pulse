import os
import sys

# Make scripts/*.py importable as plain modules (e.g. `import build_dataset`).
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
