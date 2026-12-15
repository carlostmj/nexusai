"""Eventos de progresso locais à execução da ferramenta."""
import re
import sys
from contextvars import ContextVar
from typing import Callable

from .deadline import current_deadline

tool_output_sink_var: ContextVar[Callable | None] = ContextVar("tool_output_sink", default=None)


def report(stage: str, percent: int | None = None, detail: str = "") -> None:
    sink = tool_output_sink_var.get()
    if sink:
        deadline = current_deadline.get()
        if deadline:
            deadline.progress()
        sink({"stage": stage, "percent": percent, "detail": detail,
              "timeout": deadline.seconds if deadline else None})


class ImageProgress:
    def __init__(self, steps: int):
        self.steps = steps
        self.step = 0
        self.buffer = ""
        self.decoding = False
        self.loaded = 0

    def loading(self, pid: int, size: int) -> bool:
        """Estima a leitura dos pesos pelo contador de bytes do processo no Windows."""
        if sys.platform != "win32" or not size or self.step or self.decoding:
            return False
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            counters = (ctypes.c_uint64 * 6)()
            if not kernel.GetProcessIoCounters(wintypes.HANDLE(handle), ctypes.byref(counters)):
                return False
            # Leitura repetida do mmap passa do tamanho do arquivo. A barra aqui
            # indica somente uma estimativa da fase de carregamento, nunca o total.
            pct = min(70, counters[3] * 65 // size + 5)
            if pct > self.loaded:
                self.loaded = pct
                report("Carregando modelo", pct, "Leitura dos pesos · estimativa")
                return True
            return False
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))

    def feed(self, chunk: bytes) -> None:
        self.buffer = (self.buffer + chunk.decode(errors="ignore"))[-4096:]
        for line in re.split(r"[\r\n]", self.buffer):
            if self.decoding:
                break
            if re.search(r"decoding (?:first stage|latents?|image)|saving image", line, re.I):
                self.decoding = True
                report("Finalizando imagem", 95, "Amostragem concluída")
                break
            for match in re.finditer(r"\b(\d+)\s*/\s*(\d+)\b", line, re.I):
                current, total = map(int, match.groups())
                if total == self.steps and self.step < current <= total:
                    self.step = current
                    report("Gerando imagem", min(95, 70 + round(25 * current / total)),
                           f"Amostragem · passo {current} de {total}")
        self.buffer = re.split(r"[\r\n]", self.buffer)[-1][-256:]
