from pathlib import Path
import sys

# Ensure project root is in sys.path
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PySide6.QtWidgets import QApplication

from src.database.database import MusicDatabase
from src.ui.ui import MusicWindow

if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mplayer.musicapp.app.1.0")
        except Exception:
            pass

    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent

    import time
    import traceback

    def excepthook(exc_type, exc_val, exc_tb):
        msg = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        try:
            log_file = base / "crash.log"
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Uncaught Exception:\n{msg}\n")
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_val, exc_tb)

    sys.excepthook = excepthook

    app = QApplication([])
    
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QSplashScreen
    from src import __version__
    from src.ui import theme

    # Theme first, so splash, window icon and every inline style already use it.
    theme.install()
    db = MusicDatabase(base / "music_library.db")
    qss_path = base / "assets" / "themes" / "dark.qss"
    qss = qss_path.read_text(encoding="utf-8") if qss_path.exists() else ""
    active = theme.apply(app, db.get_setting("theme", theme.DEFAULT_THEME), qss)

    splash = QSplashScreen(theme.splash_pixmap(active, __version__), Qt.WindowStaysOnTopHint)
    splash.show()
    app.processEvents()

    window = MusicWindow(db, base / "Music")
    QTimer.singleShot(1000, lambda: (window.show(), splash.finish(window)))
    
    app.exec()
