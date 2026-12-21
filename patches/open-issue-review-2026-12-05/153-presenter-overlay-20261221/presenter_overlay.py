"""Isolated GTK3/X11 laser renderer candidate; never injects mouse or keys.

Create and use on the already initialized GTK GUI thread. The caller must
supply one session-unique token and the current model/permission callback.
No capability or transport is registered by this module.
"""
import ctypes as C
import math
import os
import threading

P, I, D, U, L = C.c_void_p, C.c_int, C.c_double, C.c_uint, C.c_ulong
DRAW = C.CFUNCTYPE(I, P, P, P)


def bind(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


class X11Overlay:
    def __init__(self):
        self.thread = threading.get_ident()
        self.window = None
        self.draw_callback = None
        self.gtk = C.CDLL('libgtk-3.so.0')
        self.gdk = C.CDLL('libgdk-3.so.0')
        self.cairo = C.CDLL('libcairo.so.2')
        self.gobject = C.CDLL('libgobject-2.0.so.0')
        self.screen = None
        self.display = None
        self._init()

    def _thread(self):
        if threading.get_ident() != self.thread:
            raise RuntimeError('presenter_gui_thread_required')

    def _init(self):
        gdk, gtk, ca, go = self.gdk, self.gtk, self.cairo, self.gobject
        self.display = bind(gdk, 'gdk_display_get_default', P)()
        if not self.display or os.environ.get('WAYLAND_DISPLAY') or os.environ.get('XDG_SESSION_TYPE') == 'wayland':
            raise RuntimeError('presenter_x11_required')
        xtype = bind(gdk, 'gdk_x11_display_get_type', C.c_size_t)()
        if not bind(go, 'g_type_check_instance_is_a', I, P, C.c_size_t)(self.display, xtype):
            raise RuntimeError('presenter_x11_required')
        self.screen = bind(gdk, 'gdk_display_get_default_screen', P, P)(self.display)
        self.composited = bind(gdk, 'gdk_screen_is_composited', I, P)
        self.rgba = bind(gdk, 'gdk_screen_get_rgba_visual', P, P)
        self.input_shapes = bind(gdk, 'gdk_display_supports_input_shapes', I, P)
        self.hide_window = bind(gtk, 'gtk_widget_hide', None, P)
        self.destroy_window = bind(gtk, 'gtk_widget_destroy', None, P)
        self.show_window = bind(gtk, 'gtk_widget_show', None, P)
        self.move_window = bind(gtk, 'gtk_window_move', None, P, I, I)
        self.get_window = bind(gtk, 'gtk_widget_get_window', P, P)
        self.shape = bind(gdk, 'gdk_window_input_shape_combine_region', None, P, P, I, I)
        self.region = bind(ca, 'cairo_region_create', P)
        self.region_destroy = bind(ca, 'cairo_region_destroy', None, P)
        self.region_status = bind(ca, 'cairo_region_status', I, P)
        self.set_operator = bind(ca, 'cairo_set_operator', None, P, I)
        self.set_rgba = bind(ca, 'cairo_set_source_rgba', None, P, D, D, D, D)
        self.paint = bind(ca, 'cairo_paint', None, P)
        self.arc = bind(ca, 'cairo_arc', None, P, D, D, D, D, D)
        self.fill = bind(ca, 'cairo_fill', None, P)
        if not self.available():
            raise RuntimeError('presenter_compositor_or_input_shape_unavailable')
        window = bind(gtk, 'gtk_window_new', P, I)(1)  # GTK_WINDOW_POPUP
        if not window:
            raise RuntimeError('presenter_window_unavailable')
        self.window = window
        try:
            bind(gtk, 'gtk_widget_set_visual', None, P, P)(window, self.rgba(self.screen))
            bind(gtk, 'gtk_widget_set_app_paintable', None, P, I)(window, 1)
            bind(gtk, 'gtk_window_set_accept_focus', None, P, I)(window, 0)
            bind(gtk, 'gtk_window_set_focus_on_map', None, P, I)(window, 0)
            bind(gtk, 'gtk_window_set_default_size', None, P, I, I)(window, 24, 24)
            bind(gtk, 'gtk_window_set_resizable', None, P, I)(window, 0)
            self.draw_callback = DRAW(self._draw)
            handler = bind(go, 'g_signal_connect_data', L, P, C.c_char_p, DRAW, P, P, U)(
                window, b'draw', self.draw_callback, None, None, 0)
            if not handler:
                raise RuntimeError('presenter_draw_unavailable')
            bind(gtk, 'gtk_widget_realize', None, P)(window)
            self._empty_shape()
        except Exception:
            self.close()
            raise

    def available(self):
        self._thread()
        return bool(self.screen and self.composited(self.screen) and self.rgba(self.screen)
                    and self.input_shapes(self.display))

    def _empty_shape(self):
        gw = self.get_window(self.window)
        if not gw:
            raise RuntimeError('presenter_window_unavailable')
        region = self.region()
        if not region:
            raise RuntimeError('presenter_region_unavailable')
        try:
            if self.region_status(region):
                raise RuntimeError('presenter_region_unavailable')
            self.shape(gw, region, 0, 0)
        finally:
            self.region_destroy(region)

    def _draw(self, _widget, cr, _data):
        self.set_operator(cr, 1)  # SOURCE: clear alpha on every draw
        self.set_rgba(cr, 0, 0, 0, 0)
        self.paint(cr)
        self.set_operator(cr, 2)  # OVER
        for radius, color in [(11, (1, 0, 0, .35)), (6, (1, 0, 0, .95)), (2, (1, 1, 1, 1))]:
            self.set_rgba(cr, *color)
            self.arc(cr, 12, 12, radius, 0, 2 * math.pi)
            self.fill(cr)
        return 1

    def show(self, x, y):
        self._thread()
        if not self.window or not self.available():
            self.hide()
            return False
        self.move_window(self.window, x - 12, y - 12)
        # Reapply before every map, not after a potentially interactive window.
        self._empty_shape()
        self.show_window(self.window)
        return True

    def hide(self):
        self._thread()
        if self.window:
            self.hide_window(self.window)

    def close(self):
        self._thread()
        if self.window:
            self.hide_window(self.window)
            self.destroy_window(self.window)
            self.window = None
            self.draw_callback = None


class RendererSession:
    """One GUI-thread renderer, one unforgeable in-process session identity.

    `tick` must be scheduled on the GUI thread even when no packets arrive.
    `geometry` returns the current selected monitor logical (x,y,w,h).
    The transport must revoke the permission callback when the lease ends.
    """
    def __init__(self, owner, model, permitted, geometry, overlay):
        if owner is None:
            raise ValueError('presenter_session_required')
        self.owner, self.model, self.permitted = owner, model, permitted
        self.geometry, self.overlay = geometry, overlay
        self.thread = threading.get_ident()
        self.closed = False
        try:
            self.initial_geometry = geometry()
            if not self._valid_geometry(self.initial_geometry):
                raise ValueError('presenter_geometry_invalid')
        except Exception:
            self.close(owner)
            raise

    @staticmethod
    def _valid_geometry(g):
        return isinstance(g, tuple) and len(g) == 4 and all(type(v) is int for v in g) and g[2] > 0 and g[3] > 0

    def _thread(self):
        if threading.get_ident() != self.thread:
            raise RuntimeError('presenter_gui_thread_required')

    def tick(self, owner):
        self._thread()
        if self.closed or owner is not self.owner:
            return False
        try:
            g = self.geometry()
            if self.permitted() is not True or g != self.initial_geometry or not self.overlay.available():
                self.close(owner)
                return False
            point = self.model.position(owner)
            if point is None:
                self.overlay.hide()
                return True
            x, y = point
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError('presenter_point_invalid')
            left, top, width, height = g
            if not self.overlay.show(left + round(x * (width - 1)), top + round(y * (height - 1))):
                self.close(owner)
                return False
            return True
        except Exception:
            self.close(owner)
            return False

    def close(self, owner):
        self._thread()
        if self.closed or owner is not self.owner:
            return False
        self.closed = True
        try:
            self.overlay.close()
        finally:
            self.model.disarm(owner)
        return True
