"""Private Xvfb + picom test. No input is sent to the user's display."""
import ctypes as C
import os
import select
import subprocess
import threading
import time
from PIL import ImageGrab
from presenter_overlay import X11Overlay, RendererSession, bind, P, I, L


class Model:
    def __init__(self, owner):
        self.owner = owner
        self.point = None
        self.disarmed = []

    def position(self, owner):
        return self.point if owner is self.owner else None

    def disarm(self, owner):
        self.disarmed.append(owner)
        if owner is self.owner:
            self.owner = None


def main():
    xvfb = subprocess.Popen(['Xvfb', '-displayfd', '1', '-screen', '0', '640x480x24', '-nolisten', 'tcp'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    compositor = None
    try:
        ready, _, _ = select.select([xvfb.stdout], [], [], 5)
        assert ready
        number = xvfb.stdout.readline().strip()
        assert number.isdigit() and xvfb.poll() is None
        os.environ['DISPLAY'] = ':' + number
        os.environ['GDK_BACKEND'] = 'x11'
        os.environ.pop('WAYLAND_DISPLAY', None)
        os.environ.pop('XDG_SESSION_TYPE', None)
        gtk = C.CDLL('libgtk-3.so.0'); gdk = C.CDLL('libgdk-3.so.0')
        x11 = C.CDLL('libX11.so.6'); xext = C.CDLL('libXext.so.6')
        assert bind(gtk, 'gtk_init_check', I, P, P)(None, None)
        d = bind(gdk, 'gdk_display_get_default', P)()
        assert bind(gdk, 'gdk_display_get_name', C.c_char_p, P)(d).decode() == os.environ['DISPLAY']
        xd = bind(gdk, 'gdk_x11_display_get_xdisplay', P, P)(d)
        screen = bind(gdk, 'gdk_screen_get_default', P)()
        composited = bind(gdk, 'gdk_screen_is_composited', I, P)
        pending = bind(gtk, 'gtk_events_pending', I)
        iteration = bind(gtk, 'gtk_main_iteration_do', I, I)
        sync = bind(x11, 'XSync', I, P, I)
        def drain():
            end = time.monotonic() + .2
            while time.monotonic() < end:
                sync(xd, 0)
                for _ in range(100):
                    if not pending(): break
                    iteration(0)
                time.sleep(.01)
        def wait_for(predicate):
            for _ in range(20):
                drain()
                if predicate(): return
            raise AssertionError('condition timeout')
        def pix(x, y):
            return ImageGrab.grab(xdisplay=os.environ['DISPLAY']).convert('RGB').getpixel((x,y))
        def visible(overlay):
            return bool(overlay.window and bind(gdk, 'gdk_window_is_visible', I, P)(overlay.get_window(overlay.window)))
        def rectangles(overlay):
            xid = bind(gdk, 'gdk_x11_window_get_xid', L, P)(overlay.get_window(overlay.window))
            count, ordering = I(-1), I()
            ptr = bind(xext, 'XShapeGetRectangles', P, P, L, I, C.POINTER(I), C.POINTER(I))(xd, xid, 2, C.byref(count), C.byref(ordering))
            if ptr: bind(x11, 'XFree', I, P)(ptr)
            return count.value
        def focus():
            value, revert = L(), I()
            bind(x11, 'XGetInputFocus', I, P, C.POINTER(L), C.POINTER(I))(xd, C.byref(value), C.byref(revert))
            return value.value
        assert not composited(screen)
        try: X11Overlay()
        except RuntimeError as e: assert str(e) == 'presenter_compositor_or_input_shape_unavailable'
        else: raise AssertionError('unexpected non-composited availability')
        print('PASS no compositor: fail closed before creating overlay')
        compositor = subprocess.Popen(['picom', '--config', '/dev/null', '--backend', 'xrender', '--no-vsync'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        wait_for(lambda: composited(screen))
        # A known green background inside the isolated display.
        base = bind(gtk, 'gtk_window_new', P, I)(0)
        bind(gtk, 'gtk_window_set_default_size', None, P, I, I)(base, 500, 400)
        bind(gtk, 'gtk_window_move', None, P, I, I)(base, 20, 20)
        from presenter_overlay import DRAW, D, U
        ca = C.CDLL('libcairo.so.2'); go = C.CDLL('libgobject-2.0.so.0')
        @DRAW
        def draw_base(w, cr, data):
            bind(ca, 'cairo_set_source_rgb', None, P, D, D, D)(cr, 0, .5, 0)
            bind(ca, 'cairo_paint', None, P)(cr)
            return 1
        bind(go, 'g_signal_connect_data', L, P, C.c_char_p, DRAW, P, P, U)(base, b'draw', draw_base, None, None, 0)
        bind(gtk, 'gtk_widget_show', None, P)(base)
        drain()
        gw = bind(gtk, 'gtk_widget_get_window', P, P)(base)
        xid = bind(gdk, 'gdk_x11_window_get_xid', L, P)(gw)
        bind(x11, 'XSetInputFocus', I, P, L, I, L)(xd, xid, 1, 0)
        drain()
        assert focus() == xid
        background = pix(200, 200)
        assert background[1] > 100 and background[0] < 10, background
        bad_owner = object(); bad_model = Model(bad_owner); bad_overlay = X11Overlay()
        def invalid_geometry(): raise RuntimeError('geometry unavailable')
        try: RendererSession(bad_owner, bad_model, lambda: True, invalid_geometry, bad_overlay)
        except RuntimeError as exc: assert str(exc) == 'geometry unavailable'
        else: raise AssertionError('unexpected geometry availability')
        assert not bad_overlay.window and bad_model.disarmed == [bad_owner]
        print('PASS geometry initialization failure cleans up window and session')
        owner, stranger = object(), object()
        model = Model(owner)
        permission = [True]; geometry = [(0,0,640,480)]
        overlay = X11Overlay()
        session = RendererSession(owner, model, lambda: permission[0], lambda: geometry[0], overlay)
        assert not visible(overlay) and rectangles(overlay) == 0
        model.point = (200/639,200/479)
        assert session.tick(owner)
        drain()
        center, red, corner = pix(200,200), pix(204,200), pix(211,211)
        assert min(center) > 220, center
        assert red[0] > 210 and red[1] < 30, red
        assert corner == background, (corner, background)
        assert focus() == xid and rectangles(overlay) == 0
        print('PASS composited laser: white center, red ring, transparent corner, empty input region, unchanged focus', center, red, corner)
        assert session.tick(stranger) is False and session.close(stranger) is False and visible(overlay)
        model.point = (260/639,220/479)
        assert session.tick(owner)
        drain()
        assert pix(200,200) == background and min(pix(260,220)) > 220 and rectangles(overlay) == 0
        print('PASS movement removes previous marker; foreign owner cannot update or close')
        errors=[]
        def wrong_thread():
            try: session.tick(owner)
            except RuntimeError as exc: errors.append(str(exc))
        thread=threading.Thread(target=wrong_thread); thread.start(); thread.join()
        assert errors == ['presenter_gui_thread_required'] and visible(overlay)
        print('PASS wrong-thread tick rejected without touching GTK')
        model.point=None
        assert session.tick(owner)
        drain(); assert not visible(overlay) and pix(260,220) == background
        model.point=(200/639,200/479)
        assert session.tick(owner)
        drain(); assert visible(overlay) and rectangles(overlay) == 0
        print('PASS idle/stop state hides; remap maintains empty region')
        permission[0]=False
        assert not session.tick(owner) and session.closed and not overlay.window and model.disarmed == [owner]
        drain(); assert pix(200,200) == background and not session.tick(owner)
        print('PASS permission revocation destroys renderer and stale tick cannot remap')
        owner=object(); model=Model(owner); model.point=(.3,.3); permission[0]=True
        overlay=X11Overlay(); session=RendererSession(owner,model,lambda:permission[0],lambda:geometry[0],overlay)
        assert session.tick(owner)
        geometry[0]=(0,0,320,240)
        assert not session.tick(owner) and session.closed and not overlay.window
        print('PASS geometry change invalidates old session')
        geometry[0]=(0,0,640,480); owner=object(); model=Model(owner); model.point=(.3,.3)
        overlay=X11Overlay(); session=RendererSession(owner,model,lambda:True,lambda:geometry[0],overlay)
        assert session.tick(owner)
        compositor.terminate(); compositor.wait(timeout=5); compositor=None
        wait_for(lambda: not composited(screen))
        assert not session.tick(owner) and session.closed and not overlay.window
        print('PASS compositor loss destroys renderer before next map')
        bind(gtk, 'gtk_widget_destroy', None, P)(base)
    finally:
        if compositor is not None:
            compositor.terminate(); compositor.wait(timeout=5)
        xvfb.terminate(); xvfb.wait(timeout=5)


if __name__ == '__main__':
    main()
