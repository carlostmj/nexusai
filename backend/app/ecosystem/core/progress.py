"""Eventos de progresso locais à execução da ferramenta."""
import re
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
        self.tensor_total: int | None = None
        self.completed_tensors = 0
        self.current_tensor_total = 0
        self.current_tensor_step = 0
        self.loading_percent = 0

    def feed(self, chunk: bytes) -> None:
        self.buffer = (self.buffer + chunk.decode(errors="ignore"))[-8192:]
        for line in re.split(r"[\r\n]", self.buffer):
            if self.decoding:
                break
            loading = re.search(r"\bloading\s+(\d+)\s*/\s*(\d+)\s+tensors\b", line, re.I)
            if loading:
                phase_total, tensor_total = map(int, loading.groups())
                if self.current_tensor_total and (
                    phase_total != self.current_tensor_total or tensor_total != self.tensor_total
                ):
                    self.completed_tensors = min(
                        tensor_total,
                        self.completed_tensors + self.current_tensor_total,
                    )
                    self.current_tensor_step = 0
                if not self.current_tensor_total or (
                    phase_total != self.current_tensor_total or tensor_total != self.tensor_total
                ):
                    self.current_tensor_total = phase_total
                    self.tensor_total = tensor_total
                self._report_loading()
                continue
            if re.search(r"\bloading tensors completed\b", line, re.I) and self.current_tensor_total:
                self.current_tensor_step = self.current_tensor_total
                self._report_loading()
                continue
            if re.search(r"decoding (?:first stage|latents?|image)|saving image", line, re.I):
                self.decoding = True
                report("Finalizando imagem", None, "Amostragem concluída")
                break
            for match in re.finditer(r"\b(\d+)\s*/\s*(\d+)\b", line, re.I):
                current, total = map(int, match.groups())
                if self.current_tensor_total and total == self.current_tensor_total:
                    self.current_tensor_step = max(
                        self.current_tensor_step, min(current, self.current_tensor_total)
                    )
                    self._report_loading()
                    continue
                if total == self.steps and self.step < current <= total:
                    self.step = current
                    report("Gerando imagem", round(100 * current / total),
                           f"Amostragem · passo {current} de {total}")
        self.buffer = re.split(r"[\r\n]", self.buffer)[-1][-256:]

    def _report_loading(self) -> None:
        if not self.tensor_total:
            return
        loaded = min(self.tensor_total, self.completed_tensors + self.current_tensor_step)
        percent = round(100 * loaded / self.tensor_total)
        if percent <= self.loading_percent:
            return
        self.loading_percent = percent
        report("Carregando modelo", percent, f"Pesos do modelo · {loaded}/{self.tensor_total} tensores")
