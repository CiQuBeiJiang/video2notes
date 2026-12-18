"""课刻: lesson videos into notes.

Every module here prints Chinese progress lines. A Windows console (GBK or cp1252) would crash on
them, so the output streams switch to UTF-8 as soon as the package is imported, whoever imports it.
"""
from .osenv import utf8_output

utf8_output()
