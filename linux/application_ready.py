"""Content-free readiness probe for the private application display."""
import ctypes as C
import ctypes.util


class WindowAttributes(C.Structure):
    _fields_ = [
        ('x', C.c_int), ('y', C.c_int), ('width', C.c_int), ('height', C.c_int),
        ('border_width', C.c_int), ('depth', C.c_int), ('visual', C.c_void_p),
        ('root', C.c_ulong), ('window_class', C.c_int), ('bit_gravity', C.c_int),
        ('win_gravity', C.c_int), ('backing_store', C.c_int),
        ('backing_planes', C.c_ulong), ('backing_pixel', C.c_ulong),
        ('save_under', C.c_int), ('colormap', C.c_ulong), ('map_installed', C.c_int),
        ('map_state', C.c_int), ('all_event_masks', C.c_long),
        ('your_event_mask', C.c_long), ('do_not_propagate_mask', C.c_long),
        ('override_redirect', C.c_int), ('screen', C.c_void_p),
    ]


class ClassHint(C.Structure):
    _fields_ = [('name', C.c_void_p), ('window_class', C.c_void_p)]


class ApplicationDisplay:
    def __init__(self, display_name=':90'):
        self.x = C.CDLL(ctypes.util.find_library('X11'))
        self.x.XOpenDisplay.argtypes = [C.c_char_p]
        self.x.XOpenDisplay.restype = C.c_void_p
        self.x.XDefaultRootWindow.argtypes = [C.c_void_p]
        self.x.XDefaultRootWindow.restype = C.c_ulong
        self.x.XQueryTree.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(C.c_ulong),
                                     C.POINTER(C.c_ulong), C.POINTER(C.POINTER(C.c_ulong)),
                                     C.POINTER(C.c_uint)]
        self.x.XGetClassHint.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(ClassHint)]
        self.x.XGetWindowAttributes.argtypes = [C.c_void_p, C.c_ulong, C.POINTER(WindowAttributes)]
        self.x.XFree.argtypes = [C.c_void_p]
        self.x.XCloseDisplay.argtypes = [C.c_void_p]
        # A window can close between tree inspection and the attribute request.
        self.error_handler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda *_: 0)
        self.x.XSetErrorHandler.argtypes = [type(self.error_handler)]
        self.x.XSetErrorHandler(self.error_handler)
        self.display = self.x.XOpenDisplay(display_name.encode('ascii'))
        if not self.display:
            raise RuntimeError('application_display_unavailable')

    def ready(self):
        # The application window is the readiness signal. It is intentionally not
        # required to be viewable: the private display server unmaps client windows
        # while no viewer is attached, and a first launch can keep the window mapped
        # before the renderer paints. Either state used to be reported as a startup
        # failure even though the window was usable as soon as a viewer connected.
        pending = [self.x.XDefaultRootWindow(self.display)]
        checked = 0
        while pending and checked < 256:
            window = pending.pop()
            checked += 1
            attrs = WindowAttributes()
            if not self.x.XGetWindowAttributes(self.display, window, C.byref(attrs)):
                continue
            hint = ClassHint()
            classes = []
            if self.x.XGetClassHint(self.display, window, C.byref(hint)):
                for pointer in (hint.name, hint.window_class):
                    if pointer:
                        classes.append(C.string_at(pointer).decode(errors='replace').lower())
                        self.x.XFree(pointer)
            if (('com.anthropic.claude' in classes or 'claude-desktop' in classes)
                    and attrs.width >= 200 and attrs.height >= 100):
                return True
            root, parent = C.c_ulong(), C.c_ulong()
            children = C.POINTER(C.c_ulong)()
            count = C.c_uint()
            if self.x.XQueryTree(self.display, window, C.byref(root), C.byref(parent),
                                 C.byref(children), C.byref(count)):
                try:
                    pending.extend(children[index] for index in range(count.value))
                finally:
                    if children:
                        self.x.XFree(children)
        return False


if __name__ == '__main__':
    try:
        raise SystemExit(0 if ApplicationDisplay().ready() else 1)
    except (OSError, RuntimeError):
        raise SystemExit(2)
