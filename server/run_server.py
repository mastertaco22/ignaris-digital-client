"""Entry point for the packaged server (PyInstaller) and for running from source: python server/run_server.py [port]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ignaris_server.app import main

if __name__ == '__main__':
    main()
