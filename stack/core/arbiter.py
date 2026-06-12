import asyncio
from dataclasses import dataclass

from stack.config import StackConfig
from stack.models import ConflictInfo, MemoryState, ModelInfo

GB = 1024**3


@dataclass
class BudgetEntry:
    model_id: str
    memory_bytes: int
    priority: int


class Arbiter:
    def __init__(self, config: StackConfig):
        self.system_reserved = int(config.memory.system_reserved_gb * GB)
        self.stack_overhead = int(config.memory.stack_overhead_gb * GB)
        self.scan_interval = config.memory.scan_interval_s
        self.budgets: dict[str, BudgetEntry] = {}
        self._cached_meminfo: dict[str, int] = {}
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    async def start(self):
        self._cached_meminfo = self._read_meminfo()
        self._task = asyncio.create_task(self._poll_loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _poll_loop(self):
        while True:
            self._cached_meminfo = self._read_meminfo()
            await asyncio.sleep(self.scan_interval)

    @staticmethod
    def _read_meminfo() -> dict[str, int]:
        info: dict[str, int] = {}
        try:
            with open("/proc/meminfo") as f:
                for line in f:
                    parts = line.split()
                    key = parts[0].rstrip(":")
                    value = int(parts[1]) * 1024  # kB -> bytes
                    info[key] = value
        except FileNotFoundError:
            info = {"MemTotal": 128 * GB, "MemAvailable": 100 * GB}
        return info

    @property
    def total_memory(self) -> int:
        return self._cached_meminfo.get("MemTotal", 128 * GB)

    @property
    def available_memory(self) -> int:
        return self._cached_meminfo.get("MemAvailable", 100 * GB)

    @property
    def usable_pool(self) -> int:
        return self.total_memory - self.system_reserved - self.stack_overhead

    @property
    def budgeted_memory(self) -> int:
        return sum(b.memory_bytes for b in self.budgets.values())

    @property
    def free_for_models(self) -> int:
        return self.usable_pool - self.budgeted_memory

    def get_memory_state(self) -> MemoryState:
        return MemoryState(
            total_gb=round(self.total_memory / GB, 1),
            available_gb=round(self.available_memory / GB, 1),
            used_by_models_gb=round(self.budgeted_memory / GB, 1),
            system_reserved_gb=round(
                (self.system_reserved + self.stack_overhead) / GB, 1
            ),
            usable_pool_gb=round(self.usable_pool / GB, 1),
        )

    async def can_fit(self, required_bytes: int) -> bool:
        async with self._lock:
            return required_bytes <= self.free_for_models

    def evaluate(self, model: ModelInfo, all_models: list[ModelInfo]) -> dict:
        required = model.estimated_vram
        available = self.free_for_models
        feasible = required <= available
        conflicts: list[ConflictInfo] = []
        alternatives: list[dict] = []

        if not feasible:
            running = sorted(
                self.budgets.values(), key=lambda b: b.priority
            )
            accumulated = available
            for budget in running:
                conflicts.append(
                    ConflictInfo(
                        model_id=budget.model_id,
                        memory_reclaim_gb=round(budget.memory_bytes / GB, 1),
                        priority=budget.priority,
                    )
                )
                accumulated += budget.memory_bytes
                if accumulated >= required:
                    break

            alternatives = [
                {
                    "model_id": m.id,
                    "required_memory_gb": round(m.estimated_vram / GB, 1),
                    "feasible": True,
                    "note": "Fits without stopping anything",
                }
                for m in all_models
                if m.type == model.type
                and m.id != model.id
                and m.estimated_vram <= available
            ]

        return {
            "feasible": feasible,
            "required_memory_gb": round(required / GB, 1),
            "available_memory_gb": round(available / GB, 1),
            "conflicts": conflicts,
            "alternatives": alternatives,
        }

    async def reserve(self, model_id: str, memory_bytes: int, priority: int = 5):
        async with self._lock:
            self.budgets[model_id] = BudgetEntry(model_id, memory_bytes, priority)

    async def release(self, model_id: str):
        async with self._lock:
            self.budgets.pop(model_id, None)
