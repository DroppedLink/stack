import json
import struct
from pathlib import Path

from stack.config import StackConfig
from stack.database import Database
from stack.models import Backend, ModelInfo, ModelStatus, ModelType


class Registry:
    def __init__(self, config: StackConfig, db: Database):
        self.config = config
        self.db = db

    async def scan_all(self) -> list[ModelInfo]:
        discovered = []
        for path_str in self.config.registry.watched_paths:
            path = Path(path_str)
            if not path.exists():
                continue
            discovered.extend(self._scan_directory(path))

        for model in discovered:
            existing = await self.db.get_model(model.id)
            if existing and existing.status in (ModelStatus.RUNNING, ModelStatus.LOADING):
                model.status = existing.status
                model.endpoint = existing.endpoint
            await self.db.upsert_model(model)

        return discovered

    def _scan_directory(self, path: Path) -> list[ModelInfo]:
        if not path.is_dir():
            return []
        models = []
        for entry in sorted(path.iterdir()):
            if entry.is_file():
                model = self._detect_single_file(entry)
                if model:
                    models.append(model)
            elif entry.is_dir():
                files = list(entry.iterdir())
                model = self._detect_model(entry, files)
                if model:
                    models.append(model)
        return models

    def _detect_single_file(self, file: Path) -> ModelInfo | None:
        if file.suffix == ".gguf":
            return self._parse_gguf(file.parent, file)
        return None

    def _detect_model(self, base_path: Path, files: list[Path]) -> ModelInfo | None:
        file_names = {f.name for f in files}
        has_config_json = "config.json" in file_names
        has_safetensors = any(f.suffix == ".safetensors" for f in files)
        has_model_index = "model_index.json" in file_names
        has_pt_bin = any(f.suffix in (".pt", ".bin") for f in files)

        if has_model_index:
            return self._parse_diffusion(base_path, files)
        if has_config_json and has_safetensors:
            return self._parse_hf(base_path, files)
        if has_pt_bin:
            return self._parse_voice(base_path, files)
        return None

    def _parse_gguf(self, parent: Path, gguf_file: Path) -> ModelInfo:
        metadata = self._read_gguf_header(gguf_file)
        name = parent.name if gguf_file.parent != Path(
            self.config.registry.watched_paths[0]
        ) else gguf_file.stem
        model_id = self._make_id(name, metadata.get("quantization", ""))
        size = gguf_file.stat().st_size

        return ModelInfo(
            id=model_id,
            name=self._display_name(name, metadata),
            type=ModelType.LLM,
            path=str(gguf_file),
            backend=Backend.LLAMACPP,
            size_disk=size,
            estimated_vram=int(size * 1.15),
            quantization=metadata.get("quantization", ""),
            parameters=metadata.get("parameters", ""),
            status=ModelStatus.AVAILABLE,
            priority=self.config.model_defaults.priority,
            capabilities=["chat", "completion"],
        )

    def _parse_hf(self, path: Path, files: list[Path]) -> ModelInfo | None:
        config_file = path / "config.json"
        try:
            with open(config_file) as f:
                config = json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

        is_multimodal = any(
            k in config for k in ("vision_config", "image_token_id")
        )

        safetensors_files = [
            f for f in files if f.suffix == ".safetensors" and f.is_file()
        ]
        total_size = sum(f.stat().st_size for f in safetensors_files)

        name = path.name
        model_id = self._make_id(name)
        parameters = self._estimate_params(config)
        model_type = ModelType.MULTIMODAL if is_multimodal else ModelType.LLM
        capabilities = ["chat", "completion"]
        if is_multimodal:
            capabilities.append("vision")

        return ModelInfo(
            id=model_id,
            name=self._display_name(name, {"parameters": parameters}),
            type=model_type,
            path=str(path),
            backend=Backend.VLLM,
            size_disk=total_size,
            estimated_vram=int(total_size * 1.3),
            quantization="FP16",
            parameters=parameters,
            status=ModelStatus.AVAILABLE,
            priority=self.config.model_defaults.priority,
            capabilities=capabilities,
        )

    def _parse_diffusion(self, path: Path, files: list[Path]) -> ModelInfo | None:
        index_file = path / "model_index.json"
        try:
            with open(index_file) as f:
                json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

        total_size = sum(
            f.stat().st_size for f in path.rglob("*.safetensors") if f.is_file()
        )
        if total_size == 0:
            total_size = sum(
                f.stat().st_size for f in path.rglob("*") if f.is_file()
            )

        name = path.name
        model_id = self._make_id(name)

        return ModelInfo(
            id=model_id,
            name=self._display_name(name, {}),
            type=ModelType.IMAGE_GEN,
            path=str(path),
            backend=Backend.DIFFUSERS,
            size_disk=total_size,
            estimated_vram=int(total_size * 1.1),
            quantization="FP16",
            status=ModelStatus.AVAILABLE,
            priority=self.config.model_defaults.priority,
            capabilities=["image_generation"],
        )

    def _parse_voice(self, path: Path, files: list[Path]) -> ModelInfo:
        model_files = [f for f in files if f.suffix in (".pt", ".bin")]
        total_size = sum(f.stat().st_size for f in model_files)

        name = path.name
        model_id = self._make_id(name)
        capabilities = (
            ["text_to_speech"] if "tts" in name.lower()
            else ["speech_to_text"]
        )

        return ModelInfo(
            id=model_id,
            name=self._display_name(name, {}),
            type=ModelType.VOICE,
            path=str(model_files[0]) if model_files else str(path),
            backend=Backend.WHISPER,
            size_disk=total_size,
            estimated_vram=int(total_size * 1.1),
            status=ModelStatus.AVAILABLE,
            priority=self.config.model_defaults.priority,
            capabilities=capabilities,
        )

    # --- GGUF header parsing ---

    def _read_gguf_header(self, path: Path) -> dict:
        try:
            with open(path, "rb") as f:
                magic = f.read(4)
                if magic != b"GGUF":
                    return {}
                _version = struct.unpack("<I", f.read(4))[0]
                _tensor_count = struct.unpack("<Q", f.read(8))[0]
                metadata_kv_count = struct.unpack("<Q", f.read(8))[0]

                result: dict[str, str] = {}
                for _ in range(min(metadata_kv_count, 100)):
                    key_len = struct.unpack("<Q", f.read(8))[0]
                    key = f.read(key_len).decode("utf-8", errors="replace")
                    value_type = struct.unpack("<I", f.read(4))[0]
                    value = self._read_gguf_value(f, value_type)
                    if isinstance(value, str):
                        result[key] = value
                    elif isinstance(value, int) and key == "general.quantization_version":
                        result["quantization_version"] = str(value)
                return result
        except (OSError, struct.error):
            return {}

    @staticmethod
    def _read_gguf_value(f, value_type: int):
        readers = {
            0: lambda: struct.unpack("<B", f.read(1))[0],
            1: lambda: struct.unpack("<b", f.read(1))[0],
            2: lambda: struct.unpack("<H", f.read(2))[0],
            3: lambda: struct.unpack("<h", f.read(2))[0],
            4: lambda: struct.unpack("<I", f.read(4))[0],
            5: lambda: struct.unpack("<i", f.read(4))[0],
            6: lambda: struct.unpack("<f", f.read(4))[0],
            7: lambda: struct.unpack("<?", f.read(1))[0],
            8: lambda: Registry._read_gguf_string(f),
        }
        return readers.get(value_type, lambda: None)()

    @staticmethod
    def _read_gguf_string(f) -> str:
        length = struct.unpack("<Q", f.read(8))[0]
        return f.read(length).decode("utf-8", errors="replace")

    # --- Helpers ---

    @staticmethod
    def _make_id(name: str, quant: str = "") -> str:
        base = name.lower().replace(" ", "-").replace("_", "-")
        if quant:
            base += f"-{quant.lower()}"
        return base

    @staticmethod
    def _display_name(name: str, metadata: dict) -> str:
        parts = name.replace("-", " ").replace("_", " ").split()
        return " ".join(p.capitalize() for p in parts)

    @staticmethod
    def _estimate_params(config: dict) -> str:
        n_layers = config.get("num_hidden_layers", config.get("n_layer", 0))
        hidden = config.get("hidden_size", config.get("n_embd", 0))
        if n_layers and hidden:
            total = 12 * n_layers * hidden * hidden
            if total >= 1e9:
                return f"{total / 1e9:.0f}B"
            if total >= 1e6:
                return f"{total / 1e6:.0f}M"
        return ""
