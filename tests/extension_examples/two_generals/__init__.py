"""Test-only extension package selecting two production general classes.

The example lives outside the simulator's source tree. The loader imports it
under a digest-scoped name, and its package is assembled only from general
classes; no skill table or separate skill module is needed.
"""

from generals import SunQuan, ZhangFei
from sgs.rules.sdk import ExtensionPackage

SGS_EXTENSION = ExtensionPackage.from_generals(
    name="test.two-generals",
    version="1.0.0",
    generals=(SunQuan, ZhangFei),
    cards=("杀",),
)
