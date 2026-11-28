# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from lib import jsunpack


def unpack(source):
    """Pure-Python P.A.C.K.E.R. unpacker (replaces unsafe js2py + eval)."""
    return jsunpack.unpack(source)
