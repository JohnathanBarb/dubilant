"""Open the window: check that Tk and a display exist, then run its main loop."""

NO_TKINTER = "The window needs Tkinter, which this Python installation does not include."
NO_DISPLAY = "No graphical display is available. Use 'dubilant --help' for terminal commands."


class WindowUnavailable(Exception):
    """The window cannot be opened here; the message says why, in one line."""


def run_gui() -> None:
    """Run the window until it is closed."""
    # Imported here: a Python without Tkinter must still be able to import this module.
    try:
        import tkinter
    except ImportError as error:
        raise WindowUnavailable(NO_TKINTER) from error

    from dubilant.presentation.bootstrap import build_services, default_output_directory
    from dubilant.presentation.gui.window import MainWindow

    try:
        root = tkinter.Tk()
    except tkinter.TclError as error:
        # Only a missing display is expected; a broken Tcl/Tk installation is not.
        if "display" not in str(error):
            raise
        raise WindowUnavailable(NO_DISPLAY) from error
    MainWindow(root, build_services, default_output_directory())
    root.mainloop()
