"""Importing this package registers every API handler module."""
import importlib
import pkgutil

for _m in pkgutil.iter_modules(__path__):
    importlib.import_module(__name__ + "." + _m.name)
