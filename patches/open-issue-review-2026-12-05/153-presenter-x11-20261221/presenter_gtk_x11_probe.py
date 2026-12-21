"""GTK3/X11 overlay feasibility in a private Xvfb; no Magnolie GUI or real session.

Uses the installed C ABI (PyGObject is not required). All focus and pointer
operations target ONLY the fresh server started by this process.
"""
import ctypes as C
import ctypes.util
import os
import select
import subprocess


def bind(lib, name, result, *args):
    function = getattr(lib, name)
    function.restype = result
    function.argtypes = args
    return function


def probe(display_name):
    os.environ['DISPLAY'] = display_name
    os.environ['GDK_BACKEND'] = 'x11'
    os.environ.pop('WAYLAND_DISPLAY', None)
    p, i, u, ul = C.c_void_p, C.c_int, C.c_uint, C.c_ulong
    gtk = C.CDLL(ctypes.util.find_library('gtk-3'))
    gdk = C.CDLL(ctypes.util.find_library('gdk-3'))
    x11 = C.CDLL(ctypes.util.find_library('X11'))
    xext = C.CDLL(ctypes.util.find_library('Xext'))
    cairo = C.CDLL(ctypes.util.find_library('cairo'))
    assert bind(gtk, 'gtk_init_check', i, p, p)(None, None), 'GTK display unavailable'
    display = bind(gdk, 'gdk_display_get_default', p)()
    name = bind(gdk, 'gdk_display_get_name', C.c_char_p, p)(display).decode()
    assert name == display_name, (name, display_name)
    xd = bind(gdk, 'gdk_x11_display_get_xdisplay', p, p)(display)
    root = bind(x11, 'XDefaultRootWindow', ul, p)(xd)
    sync = bind(x11, 'XSync', i, p, i)
    event_base, error_base = i(), i()
    assert bind(xext, 'XShapeQueryExtension', i, p, C.POINTER(i), C.POINTER(i))(
        xd, C.byref(event_base), C.byref(error_base)), 'X Shape unavailable'
    pending = bind(gtk, 'gtk_events_pending', i)
    iteration = bind(gtk, 'gtk_main_iteration_do', i, i)
    show = bind(gtk, 'gtk_widget_show', None, p)
    hide = bind(gtk, 'gtk_widget_hide', None, p)
    destroy = bind(gtk, 'gtk_widget_destroy', None, p)
    move = bind(gtk, 'gtk_window_move', None, p, i, i)
    gdk_window = bind(gtk, 'gtk_widget_get_window', p, p)
    xid_for = bind(gdk, 'gdk_x11_window_get_xid', ul, p)
    new_window = bind(gtk, 'gtk_window_new', p, i)
    size = bind(gtk, 'gtk_window_set_default_size', None, p, i, i)
    get_focus = bind(x11, 'XGetInputFocus', i, p, C.POINTER(ul), C.POINTER(i))
    get_rectangles = bind(xext, 'XShapeGetRectangles', p, p, ul, i, C.POINTER(i), C.POINTER(i))
    query = bind(x11, 'XQueryPointer', i, p, ul, C.POINTER(ul), C.POINTER(ul),
                 C.POINTER(i), C.POINTER(i), C.POINTER(i), C.POINTER(i), C.POINTER(u))

    def drain():
        sync(xd, 0)
        for _ in range(100):
            if not pending():
                break
            iteration(0)
        sync(xd, 0)

    def focus():
        current, revert = ul(), i()
        get_focus(xd, C.byref(current), C.byref(revert))
        return current.value

    def input_rectangles(xid):
        count, ordering = i(-1), i()
        rects = get_rectangles(xd, xid, 2, C.byref(count), C.byref(ordering))  # ShapeInput
        if rects:
            bind(x11, 'XFree', i, p)(rects)
        assert count.value >= 0
        return count.value

    def pointer_child(x, y):
        # Synthetic pointer move within this probe's private X server only.
        bind(x11, 'XWarpPointer', i, p, ul, ul, i, i, u, u, i, i)(
            xd, 0, root, 0, 0, 0, 0, x, y)
        sync(xd, 0)
        rr, child = ul(), ul()
        rx, ry, wx, wy, mask = i(), i(), i(), i(), u()
        assert query(xd, root, C.byref(rr), C.byref(child), C.byref(rx), C.byref(ry),
                     C.byref(wx), C.byref(wy), C.byref(mask))
        assert (rx.value, ry.value) == (x, y)
        return child.value

    base = new_window(0)  # GTK_WINDOW_TOPLEVEL
    size(base, 400, 300)
    move(base, 100, 100)
    show(base)
    drain()
    base_xid = xid_for(gdk_window(base))
    bind(x11, 'XSetInputFocus', i, p, ul, i, ul)(xd, base_xid, 1, 0)
    drain()
    assert focus() == base_xid
    assert pointer_child(310, 210) == base_xid
    print('PASS isolated base window receives pointer and focus')

    def popup(explicit_shape):
        window = new_window(1)  # GTK_WINDOW_POPUP
        bind(gtk, 'gtk_window_set_accept_focus', None, p, i)(window, 0)
        bind(gtk, 'gtk_window_set_focus_on_map', None, p, i)(window, 0)
        size(window, 24, 24)
        bind(gtk, 'gtk_widget_realize', None, p)(window)
        gw = gdk_window(window)
        bind(gdk, 'gdk_window_set_pass_through', None, p, i)(gw, 1)
        assert bind(gdk, 'gdk_window_get_pass_through', i, p)(gw)
        if explicit_shape:
            region = bind(cairo, 'cairo_region_create', p)()
            assert region
            try:
                bind(gdk, 'gdk_window_input_shape_combine_region', None, p, p, i, i)(gw, region, 0, 0)
            finally:
                bind(cairo, 'cairo_region_destroy', None, p)(region)
        move(window, 300, 200)
        show(window)
        drain()
        return window, gw, xid_for(gw)

    before, _, before_xid = popup(False)
    count = input_rectangles(before_xid)
    hit = pointer_child(310, 210)
    print('OBS flag alone: input rectangles =', count, 'pointer hits popup =', hit == before_xid)
    destroy(before)
    drain()
    assert pointer_child(310, 210) == base_xid
    candidate, gw, xid = popup(True)
    try:
        assert input_rectangles(xid) == 0
        assert pointer_child(310, 210) == base_xid
        print('PASS explicit empty input shape before mapping; underlying window hit')
        assert focus() == base_xid
        print('PASS focus stays on underlying window')
        ox, oy = i(), i()
        origin = bind(gdk, 'gdk_window_get_origin', i, p, C.POINTER(i), C.POINTER(i))
        origin(gw, C.byref(ox), C.byref(oy))
        assert (ox.value, oy.value) == (300, 200)
        move(candidate, 350, 240)
        drain()
        origin(gw, C.byref(ox), C.byref(oy))
        assert (ox.value, oy.value) == (350, 240)
        assert input_rectangles(xid) == 0 and pointer_child(360, 250) == base_xid
        print('PASS move preserves placement and input transparency')
        visible = bind(gdk, 'gdk_window_is_visible', i, p)
        assert visible(gw)
        hide(candidate)
        drain()
        assert not visible(gw)
        show(candidate)
        drain()
        assert visible(gw) and input_rectangles(xid) == 0
        assert pointer_child(360, 250) == base_xid and focus() == base_xid
        print('PASS hide/remap preserves input transparency and focus')
        screen = bind(gdk, 'gdk_screen_get_default', p)()
        print('composited:', bool(bind(gdk, 'gdk_screen_is_composited', i, p)(screen)))
    finally:
        destroy(candidate)
        destroy(base)
        drain()


def main():
    # Xvfb chooses a fresh display, emits its number only after it is ready.
    server = subprocess.Popen(['Xvfb', '-displayfd', '1', '-screen', '0', '640x480x24',
                               '-nolisten', 'tcp'], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
    try:
        ready, _, _ = select.select([server.stdout], [], [], 5)
        if not ready:
            raise RuntimeError('Xvfb startup timeout')
        number = server.stdout.readline().strip()
        if not number.isdigit() or server.poll() is not None:
            raise RuntimeError('Xvfb failed to supply an isolated display')
        probe(':' + number)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == '__main__':
    main()
