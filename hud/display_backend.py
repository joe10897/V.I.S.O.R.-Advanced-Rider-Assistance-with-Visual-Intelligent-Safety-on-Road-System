"""Display backend hardware abstraction layer (HAL) for V.I.S.O.R. HUD."""
from abc import ABC, abstractmethod
import os

SCREEN_W = 128
SCREEN_H = 64
VALID_MODELS = ("SH1106", "SSD1306")


def validate_oled_model(model, default: str = "SH1106") -> str:
    """Validate OLED controller model name, falling back to default."""
    if isinstance(model, str):
        candidate = model.strip().upper()
        if candidate in VALID_MODELS:
            return candidate
    return default


class DisplayBackend(ABC):
    """Abstract base class for 128x64 monochrome OLED backends."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Active controller model name (e.g. SH1106, SSD1306, UNKNOWN)."""

    @property
    @abstractmethod
    def address(self) -> int:
        """I2C address (e.g. 0x3C or 0x3D)."""

    @abstractmethod
    def display(self, img) -> None:
        """Push a 128x64 PIL image frame to the display."""

    @abstractmethod
    def contrast(self, val: int) -> None:
        """Set display brightness/contrast (0-255)."""

    @abstractmethod
    def invert(self, enabled: bool) -> None:
        """Enable or disable full-screen color inversion."""

    @abstractmethod
    def clear(self) -> None:
        """Clear the display."""

    @abstractmethod
    def close(self) -> None:
        """Release any hardware or GUI resources."""


class LumaOledBackend(DisplayBackend):
    """Raspberry Pi I2C OLED backend backed by lazy-imported luma.oled."""

    def __init__(
        self,
        port: int = 1,
        preferred_model: str = "SH1106",
        rotate: int = 0,
        width: int = SCREEN_W,
        height: int = SCREEN_H,
    ):
        self.port = port
        self.preferred_model = validate_oled_model(preferred_model)
        self.rotate = int(rotate)
        self.width = width
        self.height = height
        self._device = None
        self._model_name = "UNKNOWN"
        self._address = 0x3C

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def address(self) -> int:
        return self._address

    def init(self, preferred_model=None, rotate=None) -> bool:
        """Lazy-import luma.oled and probe SH1106/SSD1306 at 0x3C and 0x3D."""
        if preferred_model is not None:
            self.preferred_model = validate_oled_model(preferred_model)
        if rotate is not None:
            self.rotate = int(rotate)

        try:
            from luma.core.interface.serial import i2c
            from luma.oled.device import sh1106, ssd1306
        except ImportError as exc:
            print(f"[ERROR] luma.oled is not available ({exc}). Install luma.oled on Raspberry Pi or use --headless/--virtual-oled.")
            self._device = None
            return False

        if self.preferred_model == "SH1106":
            candidates = [
                ("SH1106", sh1106, 0x3C),
                ("SH1106", sh1106, 0x3D),
                ("SSD1306", ssd1306, 0x3C),
                ("SSD1306", ssd1306, 0x3D),
            ]
        else:
            candidates = [
                ("SSD1306", ssd1306, 0x3C),
                ("SSD1306", ssd1306, 0x3D),
                ("SH1106", sh1106, 0x3C),
                ("SH1106", sh1106, 0x3D),
            ]

        for model_name, driver_cls, addr in candidates:
            try:
                serial = i2c(port=self.port, address=addr)
                dev = driver_cls(serial, width=self.width, height=self.height, rotate=self.rotate)
                dev.contrast(200)
                self._device = dev
                self._model_name = model_name
                self._address = addr
                size_str = '0.96"' if model_name == "SSD1306" else '1.3"'
                print(f"[INFO] Successfully initialized {size_str} OLED ({model_name} @ 0x{addr:02X}, rotate={self.rotate})")
                return True
            except Exception:
                pass

        print(f"[ERROR] Could not initialize any OLED device on I2C port {self.port} (0x3C/0x3D). Check wiring!")
        self._device = None
        return False

    def display(self, img) -> None:
        if self._device is None:
            return
        self._device.display(img)

    def contrast(self, val: int) -> None:
        if self._device is None:
            return
        clamped = max(0, min(255, int(val)))
        self._device.contrast(clamped)

    def invert(self, enabled: bool) -> None:
        if self._device is None:
            return
        if hasattr(self._device, "invert"):
            self._device.invert(bool(enabled))
        elif hasattr(self._device, "command"):
            self._device.command(0xA7 if enabled else 0xA6)

    def clear(self) -> None:
        if self._device is None:
            return
        self._device.clear()

    def close(self) -> None:
        if self._device is None:
            return
        try:
            self._device.clear()
        except Exception:
            pass
        if hasattr(self._device, "cleanup"):
            try:
                self._device.cleanup()
            except Exception:
                pass
        self._device = None


class HeadlessOledBackend(DisplayBackend):
    """Zero-hardware OLED backend for automated tests and headless simulation."""

    def __init__(self, preferred_model: str = "SH1106", address: int = 0x3C):
        self._model_name = validate_oled_model(preferred_model)
        self._address = int(address)
        self.frames_rendered = 0
        self.last_image = None
        self.contrast_level = 200
        self.inverted = False
        self.cleared = False
        self.closed = False

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def address(self) -> int:
        return self._address

    def init(self, preferred_model=None, rotate=None) -> bool:
        if preferred_model is not None:
            self._model_name = validate_oled_model(preferred_model)
        self.contrast_level = 200
        self.closed = False
        return True

    def display(self, img) -> None:
        self.last_image = img.copy() if hasattr(img, "copy") else img
        self.frames_rendered += 1
        self.cleared = False

    def contrast(self, val: int) -> None:
        self.contrast_level = max(0, min(255, int(val)))

    def invert(self, enabled: bool) -> None:
        self.inverted = bool(enabled)

    def clear(self) -> None:
        self.cleared = True

    def close(self) -> None:
        self.clear()
        self.closed = True


class VirtualOledBackend(DisplayBackend):
    """Tkinter 4x scaled (512x256) virtual OLED window with headless fallback."""

    def __init__(
        self,
        preferred_model: str = "SH1106",
        scale: int = 4,
        address: int = 0x3C,
    ):
        self._model_name = validate_oled_model(preferred_model)
        self._address = int(address)
        self.scale = max(1, int(scale))
        self.frames_rendered = 0
        self.last_image = None
        self.contrast_level = 200
        self.inverted = False
        self.cleared = False
        self.closed = False

        self._tk = None
        self._image_mod = None
        self._image_ops = None
        self._image_tk = None
        self._root = None
        self._label = None
        self._photo = None
        self._fallback = None
        self._init_gui()

    def _activate_fallback(self, reason: str) -> None:
        print(f"[WARN] VirtualOledBackend falling back to HeadlessOledBackend: {reason}")
        self._destroy_gui()
        if self._fallback is None:
            self._fallback = HeadlessOledBackend(
                preferred_model=self._model_name,
                address=self._address,
            )
            self._fallback.frames_rendered = self.frames_rendered
            self._fallback.last_image = self.last_image
            self._fallback.contrast_level = self.contrast_level
            self._fallback.inverted = self.inverted
            self._fallback.cleared = self.cleared

    def _destroy_gui(self) -> None:
        if self._root is not None:
            try:
                self._root.destroy()
            except Exception:
                pass
        self._root = None
        self._label = None
        self._photo = None

    def _init_gui(self) -> None:
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self._activate_fallback("DISPLAY environment variable is not set")
            return

        try:
            import tkinter as tk
            from PIL import Image, ImageOps, ImageTk
        except Exception as exc:
            self._activate_fallback(f"tkinter/PIL.ImageTk unavailable ({exc})")
            return

        self._tk = tk
        self._image_mod = Image
        self._image_ops = ImageOps
        self._image_tk = ImageTk

        try:
            w = SCREEN_W * self.scale
            h = SCREEN_H * self.scale
            root = tk.Tk()
            root.title(f"V.I.S.O.R. Virtual OLED ({self._model_name})")
            root.configure(bg="black")
            root.resizable(False, False)
            root.protocol("WM_DELETE_WINDOW", self._on_window_close)

            label = tk.Label(root, width=w, height=h, bg="black", bd=0, highlightthickness=0)
            label.pack()

            self._root = root
            self._label = label
            self._fallback = None
        except Exception as exc:
            self._activate_fallback(f"failed to open Tkinter window ({exc})")

    def _on_window_close(self) -> None:
        self._activate_fallback("preview window closed")

    @property
    def is_headless_fallback(self) -> bool:
        return self._fallback is not None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def address(self) -> int:
        return self._address

    def init(self, preferred_model=None, rotate=None) -> bool:
        if preferred_model is not None:
            self._model_name = validate_oled_model(preferred_model)
        self.contrast_level = 200
        self.closed = False
        if self._fallback is not None:
            return self._fallback.init(preferred_model=self._model_name, rotate=rotate)
        if self._root is not None:
            try:
                self._root.title(f"V.I.S.O.R. Virtual OLED ({self._model_name})")
            except Exception as exc:
                self._activate_fallback(f"window update failed ({exc})")
        return True

    def _render_to_tk(self, img) -> None:
        if self._root is None or self._label is None:
            return
        frame = img.convert("L")
        if self.inverted:
            frame = self._image_ops.invert(frame)
        if self.contrast_level < 255:
            scale_factor = self.contrast_level / 255.0
            frame = frame.point(lambda p: int(p * scale_factor))
        scaled = frame.resize(
            (SCREEN_W * self.scale, SCREEN_H * self.scale),
            self._image_mod.NEAREST,
        )
        self._photo = self._image_tk.PhotoImage(scaled, master=self._root)
        self._label.configure(image=self._photo)
        self._root.update_idletasks()
        self._root.update()

    def display(self, img) -> None:
        self.last_image = img.copy() if hasattr(img, "copy") else img
        self.frames_rendered += 1
        self.cleared = False
        if self._fallback is not None:
            self._fallback.display(img)
            return
        try:
            self._render_to_tk(img)
        except Exception as exc:
            self._activate_fallback(f"render error ({exc})")

    def contrast(self, val: int) -> None:
        self.contrast_level = max(0, min(255, int(val)))
        if self._fallback is not None:
            self._fallback.contrast(self.contrast_level)

    def invert(self, enabled: bool) -> None:
        self.inverted = bool(enabled)
        if self._fallback is not None:
            self._fallback.invert(self.inverted)

    def clear(self) -> None:
        self.cleared = True
        if self._fallback is not None:
            self._fallback.clear()
            return
        if self._root is not None and self._image_mod is not None:
            try:
                blank = self._image_mod.new("1", (SCREEN_W, SCREEN_H), 0)
                self._render_to_tk(blank)
            except Exception as exc:
                self._activate_fallback(f"clear error ({exc})")

    def close(self) -> None:
        self.clear()
        self.closed = True
        if self._fallback is not None:
            self._fallback.close()
        self._destroy_gui()
