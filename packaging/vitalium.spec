# pyinstaller packaging/vitalium.spec   ->   dist/Vitalium
from iumkit.packaging import build

build("vitalium", SPECPATH)
