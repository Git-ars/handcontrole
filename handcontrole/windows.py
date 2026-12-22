"""Accès à Windows : molette, fenêtre visée et raccourcis clavier."""

from __future__ import annotations

import ctypes
import queue
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GA_ROOT = 2
SPI_GETWORKAREA = 0x0030
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
INPUT_MOUSE = 0
MOUSEEVENTF_WHEEL = 0x0800
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9
MB_ICONERROR = 0x10
DWMWA_USE_IMMERSIVE_DARK_MODE = 20

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT(ctypes.Structure):
    # MOUSEINPUT est le plus grand membre de l'union de Windows : lui seul suffit.
    _fields_ = [("type", wintypes.DWORD), ("mi", MOUSEINPUT)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class InstanceUnique:
    """Empêche d'ouvrir deux fois l'application : elles se disputeraient la webcam."""

    def __init__(self) -> None:
        self._verrou = kernel32.CreateMutexW(None, False, "handcontrole-ouvert")
        self.deja_lancee = ctypes.get_last_error() == ERROR_ALREADY_EXISTS

    def montrer_l_autre(self, titre: str) -> None:
        fenetre = user32.FindWindowW(None, titre)
        if fenetre:
            user32.ShowWindow(fenetre, SW_RESTORE)
            user32.SetForegroundWindow(fenetre)

    def liberer(self) -> None:
        kernel32.CloseHandle(self._verrou)


def montrer_erreur(titre: str, texte: str) -> None:
    user32.MessageBoxW(None, texte, titre, MB_ICONERROR)


class SystemeWindows:
    """Ce dont l'application a besoin du système."""

    def __init__(self) -> None:
        self._raccourcis: _FilRaccourcis | None = None

    def preparer(self) -> None:
        """Demande les vraies dimensions de l'écran, sans mise à l'échelle."""
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
        # Sans cela, la barre des tâches montre l'icône de Python.
        ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("handcontrole")

    def assombrir_titre(self, identifiant: int) -> None:
        """Barre de titre sombre, comme le reste. Sans effet sur un Windows trop ancien."""
        oui = ctypes.c_int(1)
        ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(
            wintypes.HWND(user32.GetAncestor(identifiant, GA_ROOT)),
            DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(oui), ctypes.sizeof(oui),
        )

    def defiler(self, unites: int) -> None:
        """Tourne la molette ; positif = descendre."""
        # Pour Windows, une molette positive remonte.
        entree = INPUT(INPUT_MOUSE, MOUSEINPUT(0, 0, -unites & 0xFFFFFFFF, MOUSEEVENTF_WHEEL, 0, 0))
        if user32.SendInput(1, ctypes.byref(entree), ctypes.sizeof(INPUT)) != 1:
            raise ctypes.WinError(ctypes.get_last_error())

    def souris_sur_fenetre_active(self) -> bool:
        """La molette agit sous la souris : évite de défiler une autre fenêtre."""
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            return False
        survolee = user32.WindowFromPoint(point)
        if not survolee:
            return False
        return user32.GetAncestor(survolee, GA_ROOT) == user32.GetForegroundWindow()

    def zone_de_travail(self) -> tuple[int, int, int, int]:
        """Écran principal sans la barre des tâches : x, y, largeur, hauteur."""
        r = wintypes.RECT()
        if not user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def ne_jamais_activer(self, identifiant: int) -> None:
        """Empêche une fenêtre de prendre la place du document quand on clique dessus."""
        racine = user32.GetAncestor(identifiant, GA_ROOT)
        style = user32.GetWindowLongW(racine, GWL_EXSTYLE)
        user32.SetWindowLongW(racine, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)

    def ecouter_raccourcis(self, lettres: str) -> tuple[queue.SimpleQueue, list[str]]:
        """Écoute Ctrl+Alt+lettre partout. Renvoie la file des appuis et les refus."""
        self._raccourcis = _FilRaccourcis(lettres)
        self._raccourcis.start()
        self._raccourcis.pret.wait()
        return self._raccourcis.appuis, self._raccourcis.refuses

    def fermer(self) -> None:
        if self._raccourcis is not None:
            self._raccourcis.arreter()


class _FilRaccourcis(threading.Thread):
    """Windows livre les raccourcis au fil qui les a enregistrés."""

    def __init__(self, lettres: str):
        super().__init__(daemon=True)
        self._lettres = lettres
        self._identifiant = 0
        self.appuis: queue.SimpleQueue = queue.SimpleQueue()
        self.refuses: list[str] = []
        self.pret = threading.Event()

    def run(self) -> None:
        self._identifiant = kernel32.GetCurrentThreadId()
        for numero, lettre in enumerate(self._lettres, start=1):
            modificateurs = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
            if not user32.RegisterHotKey(None, numero, modificateurs, ord(lettre)):
                self.refuses.append(lettre)
        self.pret.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                self.appuis.put(self._lettres[message.wParam - 1])

    def arreter(self) -> None:
        user32.PostThreadMessageW(self._identifiant, WM_QUIT, 0, 0)
        self.join(timeout=1)
