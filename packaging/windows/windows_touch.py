"""Read the optional contact rectangle from the bundled GTK WinPointer backend."""
import ctypes
from ctypes import wintypes

# REF: gdk/win32/gdkinput-winpointer.c constructs GdkEventSequence from
# pointerId. PyGObject hashes a boxed pointer by address. Treat the hash as a
# candidate only: confirm the ID, timestamp and target window with Windows.
class PointerInfo(ctypes.Structure):
    _fields_ = [
        ('type', wintypes.UINT), ('id', wintypes.UINT), ('frame', wintypes.UINT),
        ('flags', wintypes.UINT), ('device', wintypes.HANDLE), ('hwnd', wintypes.HWND),
        ('pixel', wintypes.POINT), ('himetric', wintypes.POINT),
        ('raw_pixel', wintypes.POINT), ('raw_himetric', wintypes.POINT),
        ('time', wintypes.DWORD), ('history', wintypes.UINT), ('input', wintypes.INT),
        ('keys', wintypes.DWORD), ('counter', ctypes.c_uint64), ('button', wintypes.UINT),
    ]


class TouchInfo(ctypes.Structure):
    _fields_ = [('pointer', PointerInfo), ('flags', wintypes.UINT), ('mask', wintypes.UINT),
                ('contact', wintypes.RECT), ('raw_contact', wintypes.RECT),
                ('orientation', wintypes.UINT), ('pressure', wintypes.UINT)]


_query = ctypes.windll.user32.GetPointerTouchInfo
_query.argtypes = [wintypes.UINT, ctypes.POINTER(TouchInfo)]
_query.restype = wintypes.BOOL


def broad_contact(event, sequence, surface, scale):
    pointer_id = hash(sequence)
    if not 0 < pointer_id <= 0xffff or not hasattr(surface, 'get_handle'):
        return False
    info = TouchInfo()
    if not _query(pointer_id, ctypes.byref(info)):
        return False
    p = info.pointer
    if (p.type != 2 or p.id != pointer_id or p.hwnd != surface.get_handle()
            or ((event.get_time() - p.time) & 0xffffffff) > 32 or not info.mask & 1):
        return False
    rect = info.contact
    return min(rect.right - rect.left, rect.bottom - rect.top) >= 28 * max(1, scale)
