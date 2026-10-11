"""Launch Nutrition Studio; preserve the established import interface."""
import sys
from nutrition_studio import app as _application

if __name__ == "__main__":
    _application.main()
else:
    # Use the actual module so existing callers can still patch its dependencies.
    sys.modules[__name__] = _application
