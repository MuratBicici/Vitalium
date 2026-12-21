import sys

if "--gpu-reader" in sys.argv:  # the graphics card reader, started by the program itself (see vitalium/gpureader.py)
    from vitalium.gpureader import main as read_gpu

    read_gpu()
    sys.exit(0)

from vitalium.main import main

sys.exit(main())
