# -*- coding: utf-8 -*-
# ------------------------------------------------------------
# XBMC entry point
# ------------------------------------------------------------

import os
import sys
import xbmc

# functions that on kodi 19 moved to xbmcvfs
try:
    import xbmcvfs
    xbmc.translatePath = xbmcvfs.translatePath
    xbmc.validatePath = xbmcvfs.validatePath
    xbmc.makeLegalFilename = xbmcvfs.makeLegalFilename
except:
    pass
from platformcode import config, logger

logger.info("init...")

librerias = xbmcvfs.translatePath(os.path.join(config.get_runtime_path(), 'lib')) if 'xbmcvfs' in globals() else xbmc.translatePath(os.path.join(config.get_runtime_path(), 'lib'))
if librerias not in sys.path:
    sys.path.append(librerias)
os.environ['TMPDIR'] = config.get_temp_file('')

from platformcode import launcher

if sys.argv[2] == "":
    launcher.start()

launcher.run()
