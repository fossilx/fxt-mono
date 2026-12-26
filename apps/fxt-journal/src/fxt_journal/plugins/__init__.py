"""Plugins (spec 60): the one way strategies, panel types and their settings enter the app.

`api` is what plugin authors import; `manager` discovers and loads plugins in passes.
"""

from .api import PLUGIN_API, Plugin, QtRenderer
from .manager import PluginManager, PluginStatus, load_plugins, plugins_dir

__all__ = ["PLUGIN_API", "Plugin", "QtRenderer", "PluginManager", "PluginStatus", "load_plugins", "plugins_dir"]
